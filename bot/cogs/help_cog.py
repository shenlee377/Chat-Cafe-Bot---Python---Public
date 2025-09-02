import discord
from discord.ext import commands

class HelpCog(commands.Cog):
    def __init__(self, bot):
        self.bot = bot

    @discord.app_commands.command(name='指令', description='顯示所有可用的機器人指令')
    async def show_help(self, interaction: discord.Interaction):
        embed = discord.Embed(title="機器人指令總覽", color=discord.Color.blue())
        embed.set_footer(text="已依目前程式碼更新 • 若某些指令未顯示，請通知管理員 reloadslash")

        # 1. 公告 / 基本
        embed.add_field(
            name="📢 公告與基本",
            value="""
            /公告  發布公告 (管理)
            /聊天  發布內容到指定文字頻道
            /指令  顯示本說明
            /ping  延遲測試
            """.strip(),
            inline=False
        )

        # 2. 帳號管理 (Account Cog)
        embed.add_field(
            name="👤 帳號管理",
            value="""
            /建立帳號 (create_account)  建立新帳號
            /登入 (login)  登入帳號
            /修改密碼 (change_password)  變更密碼
            /解綁Discord帳號 (unlink_discord)  解除綁定
            /確認帳號 (check_account)  檢查綁定狀態
            /更改機器人管理員 (set_admin)  設定/撤銷管理員 (管理)
            """.strip(),
            inline=False
        )

        # 3. 使用者資訊
        embed.add_field(
            name="🪪 用戶資訊",
            value="""
            /使用者  顯示自己的使用者資訊
            /查詢用戶  查詢其他用戶資料
            /搜尋使用者  以名稱搜尋用戶
            """.strip(),
            inline=False
        )

        # 4 & 5. 語音管理 (拆兩欄避免過高)
        embed.add_field(
            name="🔊 語音管理 (設定)",
            value="""
            /rename_channel  重命名語音頻道
            /set_bitrate  設定音訊碼率
            /set_rtc_region  設定伺服器區域
            /set_user_limit  設定人數上限
            /set_region  以友好名稱設定地區
            /add_admin  新增語音頻道管理員
            """.strip(),
            inline=False
        )
        embed.add_field(
            name="🔒 語音管理 (權限/控制)",
            value="""
            /mute_member  禁言成員
            /unmute_member  解除禁言
            /blacklist_member  加入黑名單
            /unblacklist_member  移出黑名單
            /enable_server_reject  開啟伺服器端拒聽
            /disable_server_reject  關閉伺服器端拒聽
            """.strip(),
            inline=False
        )

        # 6. 課程
        embed.add_field(
            name="� 課程管理",
            value="""
            /課程建立 (course_create)  建立課程
            /課程加入 (course_join)  加入課程
            /課程列表 (course_list)  查看課程
            /課程退出 (course_leave)  退出課程
            """.strip(),
            inline=False
        )

        # 7. 筆記
        embed.add_field(
            name="📝 筆記指令",
            value="""
            /筆記建立 (note_create)  建立筆記
            /筆記編輯分類 (note_edit_category)  編輯分類
            /筆記列表 (note_list)  查看列表 / 公開筆記
            /筆記搜尋 (note_search)  搜尋公開筆記
            /筆記查看 (note_view)  查看指定筆記
            /筆記附加檔案 (note_attach)  附加檔案
            /檔案上傳筆記 (file_upload_note)  上傳檔案關聯筆記
            """.strip(),
            inline=False
        )

        # 8. 檔案 (中文名稱的直接 slash 指令)
        embed.add_field(
            name="📦 檔案相關",
            value="""
            /筆記檔案列表  指定筆記的附加檔案
            /檔案列表  課程相關檔案列表
            /檔案下載  取得下載連結
            """.strip(),
            inline=False
        )

        # 9. 檢舉系統 (僅一個 slash + 文字觸發)
        embed.add_field(
            name="🚨 檢舉系統",
            value="""
            /檢舉  開啟檢舉表單
            @機器人 我要檢舉 (@用戶)  文字互動檢舉
            !檢舉紀錄 / !被檢舉紀錄  (文字指令 / 查閱紀錄)
            """.strip(),
            inline=False
        )

        # 10~14. Spotify (分組)
        embed.add_field(
            name="🎵 Spotify 基本",
            value="""
            /sp_profile  使用者資料
            /sp_scopes  已授權範圍
            /sp_playlists  前 10 個播放清單
            /sp_tracks  收藏曲目前 10
            /sp_search  搜尋 (曲/歌手/專輯)
            /sp_now  目前播放狀態
            """.strip(),
            inline=False
        )
        embed.add_field(
            name="▶️ Spotify 播放控制",
            value="""
            /sp_play_uri  播放 / 恢復
            /sp_pause  暫停
            /sp_resume  繼續
            /sp_next  下一首
            /sp_prev  上一首
            /sp_seek  跳轉秒數
            /sp_volume  設定音量
            /sp_queue_add  加入佇列
            """.strip(),
            inline=False
        )
        embed.add_field(
            name="🖥️ Spotify 裝置",
            value="""
            /sp_devices  列出裝置
            /sp_transfer  切換裝置
            """.strip(),
            inline=False
        )
        embed.add_field(
            name="👥 Spotify 一起聽",
            value="""
            /sp_party  列出或建立一起聽
            /sp_party_join  加入
            /sp_party_leave  離開
            /sp_party_disband  解散 (主持人)
            """.strip(),
            inline=False
        )
        embed.add_field(
            name="🛠️ Spotify Debug / 管理",
            value="""
            /sp_debug_link  綁定摘要 (管理)
            /sp_premium_debug  Premium 檢測 (本人)
            """.strip(),
            inline=False
        )

        # 15. 管理員工具
        embed.add_field(
            name="⚙️ 管理工具",
            value="""
            /reloadslash  重新同步斜線指令 (管理)
            """.strip(),
            inline=False
        )

        await interaction.response.send_message(embed=embed, ephemeral=True)

async def setup(bot):
    cog = HelpCog(bot)
    await bot.add_cog(cog)