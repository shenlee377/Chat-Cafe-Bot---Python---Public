import logging
from discord.ext import commands
import discord


class ICashPayCog(commands.Cog):
	def __init__(self, bot: commands.Bot):
		self.bot = bot

	async def _format_and_send(self, payload: dict, gateway_label: str):
		try:
			discord_id = payload.get('discord_id')
			amount = payload.get('amount')
			status = payload.get('status')
			order_no = payload.get('order_no')
			gateway = payload.get('gateway') or gateway_label
			content = (
				f"[{gateway.upper()}] 您的贊助付款狀態：{ '成功' if status=='paid' else '失敗' }\n"
				f"└ 訂單編號：{order_no}\n"
				f"└ 金額：${amount}"
			)
			if discord_id and str(discord_id).isdigit():
				user = self.bot.get_user(int(discord_id)) or None
				if user is None:
					try:
						user = await self.bot.fetch_user(int(discord_id))
					except Exception:
						logging.warning("無法抓取用戶 ID=%s", discord_id)
				if user:
					try:
						await user.send(content)
					except Exception:
						logging.warning("無法傳送 DM，改在日誌顯示：%s", content)
			else:
				logging.info("付款結果：%s", content)
		except Exception as e:
			logging.error(f"付款通知錯誤: {e}")

	@commands.Cog.listener()
	async def on_icashpay_payment(self, payload: dict):
		await self._format_and_send(payload, 'iCashPay')

	@commands.Cog.listener()
	async def on_paypal_payment(self, payload: dict):
		await self._format_and_send(payload, 'PayPal')


async def setup(bot: commands.Bot):
	await bot.add_cog(ICashPayCog(bot))
