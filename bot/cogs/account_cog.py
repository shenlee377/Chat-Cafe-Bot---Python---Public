import discord
from discord.ext import commands
from discord import app_commands
import hashlib
import logging
from datetime import datetime
from pymongo.errors import DuplicateKeyError

# Import AI-enhanced input utilities
try:
    from bot.utils.ai_input import SmartInputModal, AIInputProcessor, is_valid_email, sanitize_text_input
except ImportError:
    # Fallback if import fails
    SmartInputModal = None
    AIInputProcessor = None
    def is_valid_email(email): return "@" in email and "." in email
    def sanitize_text_input(text): return text.strip()

try:
    from web.db_mongo import (
        users_col,
        get_user_by_account,
        get_user_by_discord_id,
        upsert_user_account,
        update_user_discord_link,
        verify_user_password
    )
except Exception as e:
    logging.error(f"無法載入 MongoDB 模組: {e}")
    raise

def hash_password(pw: str) -> str:
    return hashlib.sha256(pw.encode('utf-8')).hexdigest()

def now_iso() -> str:
    return datetime.utcnow().isoformat()

class AccountCog(commands.Cog):
    """處理帳號與登入相關的 Slash 指令。"""
    def __init__(self, bot):
        self.bot = bot
        
    # ==== 共用檢查：是否已啟用 2FA 或 Passkey 但尚未在網站成功驗證 ====
    @staticmethod
    def _needs_web_strong_auth(user_doc: dict) -> bool:
        """若使用者啟用了 2FA 或 Passkey，但尚未有驗證時間紀錄，回傳 True 代表需要先到網站驗證。
        規則：
          - 啟用條件： twofa.secret / twofa.secret_enc 其一存在 或 passkeys 陣列有項目
          - 驗證通過判斷： twofa.last_verified 存在 或 任一 passkeys.*.last_auth_at 存在
        """
        if not isinstance(user_doc, dict):
            return False
        twofa = user_doc.get('twofa') or {}
        passkeys = user_doc.get('passkeys') or []
        twofa_enabled = bool(twofa.get('secret') or twofa.get('secret_enc'))
        passkey_enabled = bool(passkeys)
        if not (twofa_enabled or passkey_enabled):
            return False  # 沒有啟用強式驗證 => 不需要額外網站驗證
        # 是否已經有驗證紀錄
        if twofa.get('last_verified'):
            return False
        for pk in passkeys:
            if pk.get('last_auth_at'):
                return False
        return True  # 需要網站驗證

    @staticmethod
    def _strong_auth_block_message() -> str:
        return (
            "此帳號已啟用 2FA 或 Passkey，為安全起見請先至網站登入並完成強式驗證後再使用此指令。\n"
            "步驟：1) 進入 Dashboard 網站登入 2) 完成 2FA / Passkey 驗證 3) 再回到 Discord 執行指令。"
        )

    # ==== Enhanced Modal with AI validation ====
    class EnhancedAccountCreationModal(discord.ui.Modal, title="創建帳號"):
        account = discord.ui.TextInput(
            label="帳號", 
            placeholder="請輸入帳號 (3-32個字元)", 
            required=True, 
            min_length=3,
            max_length=32
        )
        password = discord.ui.TextInput(
            label="密碼", 
            placeholder="請輸入密碼 (至少6個字元)", 
            required=True, 
            style=discord.TextStyle.short, 
            min_length=6,
            max_length=32
        )
        email = discord.ui.TextInput(
            label="電子郵件", 
            placeholder="請輸入有效的電子郵件地址", 
            required=True, 
            max_length=64
        )

        def __init__(self, outer_cog: 'AccountCog'):
            super().__init__()
            self.outer_cog = outer_cog

        async def on_submit(self, interaction: discord.Interaction):
            # Sanitize inputs
            account = sanitize_text_input(self.account.value)
            password = sanitize_text_input(self.password.value)
            email = sanitize_text_input(self.email.value.lower())

            # Enhanced validation with AI utilities
            validation_errors = []
            
            # Account validation
            if len(account) < 3:
                validation_errors.append("• 帳號長度至少需要3個字元")
            elif not account.replace('_', '').replace('-', '').isalnum():
                validation_errors.append("• 帳號只能包含字母、數字、下劃線和連字符")
            
            # Password validation  
            if len(password) < 6:
                validation_errors.append("• 密碼長度至少需要6個字元")
            elif password.lower() == account.lower():
                validation_errors.append("• 密碼不能與帳號相同")
                
            # Email validation with AI utilities
            if not is_valid_email(email):
                validation_errors.append("• 電子郵件格式不正確")
                
            if validation_errors:
                error_embed = discord.Embed(
                    title="❌ 輸入驗證失敗",
                    description="請修正以下問題：\n" + "\n".join(validation_errors),
                    color=discord.Color.red()
                )
                error_embed.add_field(
                    name="💡 建議",
                    value="• 帳號：使用3-32個字母、數字或符號\n• 密碼：至少6個字元，與帳號不同\n• 電子郵件：確保格式正確 (例：user@example.com)",
                    inline=False
                )
                await interaction.response.send_message(embed=error_embed, ephemeral=True)
                return

            try:
                # Check for existing account/email
                if get_user_by_account(account):
                    await interaction.response.send_message(
                        f"❌ 帳號 '{account}' 已存在，請選擇其他帳號。", ephemeral=True)
                    return
                if users_col().find_one({'email': email}):
                    await interaction.response.send_message(
                        f"❌ 電子郵件 '{email}' 已被使用，請使用其他郵箱。", ephemeral=True)
                    return

                # Create Discord profile
                discord_profile = {
                    'id': str(interaction.user.id),
                    'username': interaction.user.name,
                    'global_name': interaction.user.global_name,
                    'avatar': (interaction.user.avatar.key if interaction.user.avatar else None),
                    'avatar_url': (interaction.user.display_avatar.url if interaction.user.display_avatar else None)
                }
                
                # Check if Discord is already linked
                existing_discord = get_user_by_discord_id(discord_profile['id'])
                if existing_discord:
                    await interaction.response.send_message(
                        f"❌ 您的 Discord 已綁定到帳號 '{existing_discord.get('account')}'。\n"
                        f"如需解除綁定，請使用 `/解除綁定` 指令。",
                        ephemeral=True)
                    return

                # Create account
                upsert_user_account(account=account, password_hash=hash_password(password), email=email)
                update_user_discord_link(account, discord_profile)
                
                # Success response with enhanced formatting
                success_embed = discord.Embed(
                    title="✅ 帳號創建成功！",
                    description="您的帳號已成功創建並自動綁定到 Discord。",
                    color=discord.Color.green()
                )
                success_embed.add_field(name="🔐 帳號", value=f"`{account}`", inline=True)
                success_embed.add_field(name="📧 電子郵件", value=f"`{email}`", inline=True)
                success_embed.add_field(name="🎮 Discord", value="已綁定", inline=True)
                success_embed.add_field(
                    name="🚀 下一步",
                    value="• 使用 `/登入` 指令來登入\n• 使用 `/使用者` 查看個人資料\n• 訪問網站 Dashboard 使用完整功能",
                    inline=False
                )
                success_embed.set_footer(text=f"創建時間：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
                
                await interaction.response.send_message(embed=success_embed, ephemeral=True)
                logging.info(f"Enhanced account created: {account} discord={discord_profile['id']}")
                
            except DuplicateKeyError:
                await interaction.response.send_message(
                    "❌ 帳號或 Discord 已被使用，請重試。", ephemeral=True)
            except Exception as e:
                logging.error(f"Enhanced account creation error: {e}")
                error_embed = discord.Embed(
                    title="❌ 系統錯誤",
                    description=f"建立帳號時發生錯誤，請稍後再試。\n\n錯誤詳情：`{str(e)[:100]}`",
                    color=discord.Color.red()
                )
                await interaction.response.send_message(embed=error_embed, ephemeral=True)

    # Keep the original modal as fallback
    class AccountCreationModal(discord.ui.Modal, title="創建帳號"):
        account = discord.ui.TextInput(label="帳號", placeholder="請輸入帳號", required=True, max_length=32)
        password = discord.ui.TextInput(label="密碼", placeholder="請輸入密碼", required=True, style=discord.TextStyle.short, max_length=32)
        email = discord.ui.TextInput(label="電子郵件", placeholder="請輸入電子郵件", required=True, max_length=64)

        def __init__(self, outer_cog: 'AccountCog'):
            super().__init__()
            self.outer_cog = outer_cog

        async def on_submit(self, interaction: discord.Interaction):
            account = self.account.value.strip()
            password = self.password.value.strip()
            email = self.email.value.strip().lower()

            if "@" not in email or "." not in email:
                await interaction.response.send_message("電子郵件格式錯誤，請重新輸入！", ephemeral=True)
                return
            if len(password) < 6:
                await interaction.response.send_message("密碼太短，請使用至少6個字符！", ephemeral=True)
                return

            try:
                if get_user_by_account(account):
                    await interaction.response.send_message("帳號已存在，請改用其他帳號。", ephemeral=True)
                    return
                if users_col().find_one({'email': email}):
                    await interaction.response.send_message("Email 已被使用，請更換。", ephemeral=True)
                    return

                discord_profile = {
                    'id': str(interaction.user.id),
                    'username': interaction.user.name,
                    'global_name': interaction.user.global_name,
                    'avatar': (interaction.user.avatar.key if interaction.user.avatar else None),
                    'avatar_url': (interaction.user.display_avatar.url if interaction.user.display_avatar else None)
                }
                existing_discord = get_user_by_discord_id(discord_profile['id'])
                if existing_discord:
                    await interaction.response.send_message(
                        f"您的 Discord 已綁定到帳號 '{existing_discord.get('account')}'，若需解除請用 /unbind_discord。",
                        ephemeral=True)
                    return

                upsert_user_account(account=account, password_hash=hash_password(password), email=email)
                update_user_discord_link(account, discord_profile)
                await interaction.response.send_message(
                    f"帳號創建成功並已綁定 Discord！\n帳號: {account}", ephemeral=True)
                logging.info(f"Account created {account} discord={discord_profile['id']}")
            except DuplicateKeyError:
                await interaction.response.send_message("帳號或 Discord 已被使用，請重試。", ephemeral=True)
            except Exception as e:
                logging.error(f"Account creation error: {e}")
                await interaction.response.send_message(f"建立帳號發生錯誤: {e}", ephemeral=True)

    # ==== Slash 指令 ====
    # 移除 name_localizations 以兼容目前 discord.py 版本
    @app_commands.command(name='create_account', description='創建一個新的咖啡廳服務生機器人用戶帳號')
    async def create_account(self, interaction: discord.Interaction):
        try:
            # Use enhanced modal if available, fallback to original
            modal_class = self.EnhancedAccountCreationModal if SmartInputModal else self.AccountCreationModal
            modal = modal_class(self)
            await interaction.response.send_modal(modal)
        except Exception as e:
            logging.error(f"Error creating account modal: {e}")
            # Fallback to original modal
            modal = self.AccountCreationModal(self)
            await interaction.response.send_modal(modal)
            
    @app_commands.command(name='創建帳號', description='創建一個新的咖啡廳服務生機器人用戶帳號')
    async def create_account_chinese(self, interaction: discord.Interaction):
        # Use the same logic as create_account
        await self.create_account(interaction)

    @app_commands.command(name='login', description='登入到您的咖啡廳服務生機器人用戶帳號')
    async def login(self, interaction: discord.Interaction, identifier: str, password: str):
        hashed_pw = hash_password(password)
        try:
            user = verify_user_password(identifier, hashed_pw)
            if not user:
                await interaction.response.send_message("登入失敗。請確認帳號/Email 與密碼。", ephemeral=True)
                logging.warning(f"登入失敗(identifier={identifier})")
                return
            # 若已啟用 2FA/Passkey 但尚未網站驗證，阻擋
            if self._needs_web_strong_auth(user):
                await interaction.response.send_message(self._strong_auth_block_message(), ephemeral=True)
                logging.info(f"login blocked strong-auth pending account={user.get('account')}")
                return
            account_name = user.get('account')
            discord_id = str(interaction.user.id)
            linked = user.get('discord', {})
            if linked and linked.get('id') and linked.get('id') != discord_id:
                await interaction.response.send_message("此帳號已綁定其他 Discord，用戶需聯繫管理員。", ephemeral=True)
                logging.warning(f"綁定衝突 {account_name} 已 {linked.get('id')} != {discord_id}")
                return
            profile = {
                'id': discord_id,
                'username': interaction.user.name,
                'global_name': interaction.user.global_name,
                'avatar': (interaction.user.avatar.key if interaction.user.avatar else None),
                'avatar_url': (interaction.user.display_avatar.url if interaction.user.display_avatar else None)
            }
            update_user_discord_link(account_name, profile)
            await interaction.response.send_message(
                f"歡迎，{account_name}！登入成功並已更新 Discord 綁定。", ephemeral=True)
            logging.info(f"{account_name} login success & discord link updated {discord_id}")
        except Exception as e:
            logging.error(f"登入流程錯誤: {e}")
            await interaction.response.send_message(f"登入錯誤: {e}", ephemeral=True)
    
    @app_commands.command(name='change_password', description='修改您的咖啡廳服務生帳號的密碼')
    async def change_password(self, interaction: discord.Interaction, account: str, old_password: str, new_password: str):
        if len(new_password) < 6:
            await interaction.response.send_message("新密碼太短，請使用至少6個字符的密碼！", ephemeral=True)
            return
        old_hash = hash_password(old_password)
        new_hash = hash_password(new_password)
        try:
            user = verify_user_password(account, old_hash)
            if not user:
                await interaction.response.send_message("帳號或舊密碼錯誤！", ephemeral=True)
                return
            if self._needs_web_strong_auth(user):
                await interaction.response.send_message(self._strong_auth_block_message(), ephemeral=True)
                logging.info(f"change_password blocked strong-auth pending account={account}")
                return
            discord_id = str(interaction.user.id)
            from config import Config
            ADMIN_USER_IDS = getattr(Config, 'ADMIN_USER_IDS', [])
            is_admin = discord_id in ADMIN_USER_IDS
            linked_id = (user.get('discord') or {}).get('id')
            if linked_id and linked_id != discord_id and not is_admin:
                await interaction.response.send_message("您只能修改自己帳號的密碼！", ephemeral=True)
                return
            users_col().update_one({'account': account}, {'$set': {'password_hash': new_hash, 'updated_at': now_iso()}})
            await interaction.response.send_message("密碼修改成功！", ephemeral=True)
            logging.info(f"{account} password changed")
        except Exception as e:
            logging.error(f"修改密碼錯誤: {e}")
            await interaction.response.send_message(f"修改密碼錯誤: {e}", ephemeral=True)
    
    @app_commands.command(name='unlink_discord', description='解除您咖啡廳機器人帳號與Discord的綁定')
    async def unbind_discord(self, interaction: discord.Interaction, account: str, password: str):
        pw_hash = hash_password(password)
        try:
            user = verify_user_password(account, pw_hash)
            if not user:
                await interaction.response.send_message("帳號或密碼錯誤！", ephemeral=True)
                return
            discord_id = str(interaction.user.id)
            from config import Config
            ADMIN_USER_IDS = getattr(Config, 'ADMIN_USER_IDS', [])
            is_admin = discord_id in ADMIN_USER_IDS
            linked_id = (user.get('discord') or {}).get('id')
            if linked_id and linked_id != discord_id and not is_admin:
                await interaction.response.send_message("您只能解除自己帳號的Discord綁定！", ephemeral=True)
                return
            users_col().update_one({'account': account}, {'$unset': {'discord': ""}, '$set': {'updated_at': now_iso()}})
            await interaction.response.send_message(f"已成功解除帳號 {account} 與 Discord 的綁定！", ephemeral=True)
            logging.info(f"{account} discord unbound")
        except Exception as e:
            logging.error(f"解除綁定錯誤: {e}")
            await interaction.response.send_message(f"解除綁定錯誤: {e}", ephemeral=True)
    
    @app_commands.command(name='set_admin', description='將某個帳號設為咖啡廳服務生機器人的管理員 (開啟/撤銷)')
    async def set_admin(self, interaction: discord.Interaction, account: str, is_admin: bool):
        discord_id = str(interaction.user.id)
        from config import Config
        ADMIN_USER_IDS = getattr(Config, 'ADMIN_USER_IDS', [])
        if discord_id not in ADMIN_USER_IDS:
            await interaction.response.send_message("您沒有權限執行此命令！", ephemeral=True)
            return
        user = get_user_by_account(account)
        if not user:
            await interaction.response.send_message(f"帳號 {account} 不存在！", ephemeral=True)
            return
        if self._needs_web_strong_auth(user):
            await interaction.response.send_message(self._strong_auth_block_message(), ephemeral=True)
            logging.info(f"set_admin blocked strong-auth pending target={account}")
            return
        users_col().update_one({'account': account}, {'$set': {'is_admin': bool(is_admin), 'updated_at': now_iso()}})
        status = "授予" if is_admin else "撤銷"
        await interaction.response.send_message(f"已{status}帳號 {account} 的管理員權限！", ephemeral=True)
        logging.info(f"admin {discord_id} {status} {account} admin flag")

    @app_commands.command(name='check_account', description='檢查您的Discord是否已綁定咖啡廳服務生的帳號')
    async def check_account(self, interaction: discord.Interaction):
        discord_id = str(interaction.user.id)
        try:
            user = get_user_by_discord_id(discord_id)
            if user:
                if self._needs_web_strong_auth(user):
                    await interaction.response.send_message(self._strong_auth_block_message(), ephemeral=True)
                    logging.info(f"check_account blocked strong-auth pending account={user.get('account')}")
                    return
                created_at = (user.get('created_at') or '')[:10]
                await interaction.response.send_message(
                    f"✅ 綁定帳號: **{user.get('account')}**\n📧 信箱: {user.get('email','(未設定)')}\n📅 建立時間: {created_at}",
                    ephemeral=True)
            else:
                await interaction.response.send_message("❌ 尚未綁定帳號，請用 /create_account 或 /login", ephemeral=True)
        except Exception as e:
            await interaction.response.send_message(f"查詢錯誤: {e}", ephemeral=True)
            logging.error(f"check_account error: {e}")

async def setup(bot):
    await bot.add_cog(AccountCog(bot))
    if not hasattr(bot, '_account_cog_error_listener_added'):
        @bot.tree.error
        async def on_app_command_error(interaction: discord.Interaction, error: discord.app_commands.AppCommandError):
            logging.error(f"Slash 指令錯誤: {error}")
            try:
                if not interaction.response.is_done():
                    await interaction.response.send_message("執行指令錯誤，已記錄。", ephemeral=True)
                else:
                    await interaction.followup.send("執行指令錯誤，已記錄。", ephemeral=True)
            except Exception:
                pass
        bot._account_cog_error_listener_added = True