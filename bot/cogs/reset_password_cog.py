import asyncio
import logging
import random
import string
from typing import Optional

import discord
from discord.ext import commands

def generate_temp_password(length: int = 12) -> str:
	"""產生臨時密碼：至少包含大小寫、數字、符號各一。"""
	length = max(8, length)
	pools = {
		'upper': string.ascii_uppercase,
		'lower': string.ascii_lowercase,
		'digits': string.digits,
		'symbols': '!@#$%^&*?_-'  # 避免過度複雜易貼不出
	}
	# 先確保必備字符
	password_chars = [
		random.choice(pools['upper']),
		random.choice(pools['lower']),
		random.choice(pools['digits']),
		random.choice(pools['symbols'])
	]
	remaining_pool = pools['upper'] + pools['lower'] + pools['digits'] + pools['symbols']
	password_chars += [random.choice(remaining_pool) for _ in range(length - len(password_chars))]
	random.shuffle(password_chars)
	return ''.join(password_chars)

async def send_temp_password(bot: discord.Client, discord_id: int | str, account: str, temp_password: str) -> bool:
	"""嘗試透過 Discord 私訊發送臨時密碼。

	回傳 True 表示已成功發送，False 代表失敗 (例如用戶關閉私訊)。
	"""
	try:
		discord_id_int = int(discord_id)
		user = bot.get_user(discord_id_int)
		if user is None:
			logging.info(f"[reset_password] 使用 fetch_user 嘗試取得 {discord_id}")
			try:
				user = await bot.fetch_user(discord_id_int)
			except Exception as fe:
				logging.warning(f"[reset_password] fetch_user({discord_id}) 失敗: {fe}")
		if user is None:
			logging.warning(f"[reset_password] 仍無法取得使用者 {discord_id}")
			return False

		# 檢查是否同在任一公會 (有時互相不是 friend 但同公會仍可 DM)
		shared_guilds = 0
		try:
			for g in bot.guilds:
				if g.get_member(discord_id_int):
					shared_guilds += 1
		except Exception:
			pass
		logging.info(f"[reset_password] user {discord_id} shared_guilds={shared_guilds}")

		embed = discord.Embed(title="臨時密碼通知", colour=discord.Colour.blue())
		embed.add_field(name="帳號", value=account, inline=False)
		embed.add_field(name="臨時密碼", value=f"`{temp_password}`", inline=False)
		embed.add_field(name="下一步", value="請盡快登入並使用 /change_password 或 https://dashboard.coffeeshoptw.com/change_password 修改為自己的新密碼。", inline=False)
		embed.set_footer(text="若非本人操作請立即聯絡管理員。")

		# 嘗試直接 DM
		try:
			await user.send(content="您申請的臨時密碼：", embed=embed)
			logging.info(f"[reset_password] 直接 DM 成功 user={discord_id}")
			return True
		except Exception as direct_err:
			logging.warning(f"[reset_password] 直接 DM 失敗，嘗試建立 channel fallback user={discord_id}: {direct_err}")
			# Fallback create_dm
			try:
				ch = await user.create_dm()
				await ch.send(content="您申請的臨時密碼：", embed=embed)
				logging.info(f"[reset_password] create_dm fallback 成功 user={discord_id}")
				return True
			except Exception as fb_err:
				logging.error(f"[reset_password] fallback DM 亦失敗 user={discord_id}: {fb_err}")
				return False
	except Exception as e:
		logging.error(f"[reset_password] 發送流程異常 user={discord_id}: {e}")
		return False

class ResetPasswordCog(commands.Cog):
	"""提供管理員手動重置使用者密碼並私訊的指令 (備援)。"""
	def __init__(self, bot):
		self.bot = bot

	@commands.has_permissions(administrator=True)
	@commands.command(name='force_reset_password')
	async def force_reset_password(self, ctx: commands.Context, account: str, discord_id: Optional[int] = None):
		"""管理員強制重置指定帳號密碼並私訊 (從 Mongo 取 Discord 綁定)。"""
		try:
			from web.db_mongo import users_col
			doc = users_col().find_one({'account': account})
			if not doc:
				await ctx.reply(f"找不到帳號 {account}")
				return
			target_discord_id = discord_id or (doc.get('discord') or {}).get('id')
			if not target_discord_id:
				await ctx.reply("該帳號尚未綁定 Discord，無法私訊。")
				return
			temp_pw = generate_temp_password()
			import hashlib, datetime
			pw_hash = hashlib.sha256(temp_pw.encode()).hexdigest()
			users_col().update_one({'account': account}, {'$set': {'password_hash': pw_hash, 'updated_at': datetime.datetime.utcnow().isoformat()}})
			ok = await send_temp_password(self.bot, target_discord_id, account, temp_pw)
			if ok:
				await ctx.reply(f"已重置並私訊帳號 {account}")
			else:
				await ctx.reply("已重置但私訊失敗 (可能關閉私訊)。")
		except Exception as e:
			logging.error(f"force_reset_password error: {e}")
			await ctx.reply(f"操作失敗: {e}")

async def setup(bot):
	await bot.add_cog(ResetPasswordCog(bot))
