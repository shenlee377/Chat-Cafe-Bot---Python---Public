import asyncio
import logging
import os
from typing import Optional

import aiohttp
import discord
from discord.ext import commands, tasks


class NotifyCog(commands.Cog):
	"""從後端輪詢通知佇列並 DM 使用者。

	後端 API: /api/admin/notify/pull
	回傳格式: { items: [ { discord_id, message, ts } ] }
	"""
	def __init__(self, bot: commands.Bot):
		self.bot = bot
		self.base_url = os.getenv('DASHBOARD_BASE_URL', 'https://dashboard.coffeeshoptw.com')
		self.session: Optional[aiohttp.ClientSession] = None
		logging.info('[notify_cog] init start base_url=%s', self.base_url)
		self.poll_notifications.start()
		logging.info('[notify_cog] poll loop started')

	def cog_unload(self):  # pragma: no cover
		try:
			self.poll_notifications.cancel()
		except Exception:
			pass
		if self.session and not self.session.closed:
			asyncio.create_task(self.session.close())

	async def _ensure_session(self):
		if self.session is None or self.session.closed:
			self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=15))

	@tasks.loop(seconds=25)
	async def poll_notifications(self):
		await self.bot.wait_until_ready()
		try:
			await self._ensure_session()
			pull_url = f"{self.base_url}/api/admin/notify/pull"
			async with self.session.get(pull_url) as resp:
				if resp.status != 200:
					try:
						body_snip = (await resp.text())[:200]
					except Exception:
						body_snip = '<<no body>>'
					logging.warning(f"[notify_cog] pull status={resp.status} body={body_snip}")
					return
				data = await resp.json()
			items = data.get('items', [])
			if not items:
				return
			logging.info(f"[notify_cog] 收到通知 {len(items)} 筆")
			delivered_ids = []
			failed_ids = []
			for item in items:
				nid = item.get('id')  # 可能為 None (fallback)
				discord_id = item.get('discord_id')
				msg = item.get('message')
				category = item.get('category')
				tag = f"id={nid} d={discord_id} cat={category}"
				if not discord_id or not msg:
					logging.warning(f"[notify_cog] skip invalid item {tag}")
					continue
				try:
					user = self.bot.get_user(int(discord_id)) or await self.bot.fetch_user(int(discord_id))
					if user:
						embed = discord.Embed(description=msg, colour=discord.Colour.orange())
						embed.set_author(name="系統通知")
						try:
							await user.send(embed=embed)
							logging.info(f"[notify_cog] DM sent {tag} len={len(msg)}")
						except Exception as se:
							logging.warning(f"[notify_cog] DM send fail {tag} err={se}")
							raise
						if nid:
							delivered_ids.append(nid)
					else:
						if nid:
							failed_ids.append(nid)
				except Exception as e:
					logging.warning(f"[notify_cog] DM {discord_id} 失敗: {e}")
					if nid:
						failed_ids.append(nid)
			# ACK
			if (delivered_ids or failed_ids):
				try:
					ack_url = f"{self.base_url}/api/admin/notify/ack"
					payload = {'delivered': delivered_ids, 'failed': failed_ids}
					async with self.session.post(ack_url, json=payload) as aresp:
						if aresp.status != 200:
							try:
								abody = (await aresp.text())[:200]
							except Exception:
								abody = '<<no body>>'
							logging.warning(f"[notify_cog] ack failed status={aresp.status} body={abody}")
						else:
							logging.info(f"[notify_cog] ack ok delivered={len(delivered_ids)} failed={len(failed_ids)}")
				except Exception as e:
					logging.warning(f"[notify_cog] ack error: {e}")
		except Exception as e:
			logging.error(f"[notify_cog] 輪詢出錯: {e}")

	@poll_notifications.before_loop
	async def before_poll(self):  # pragma: no cover
		await self.bot.wait_until_ready()


async def setup(bot: commands.Bot):  # pragma: no cover
	await bot.add_cog(NotifyCog(bot))
