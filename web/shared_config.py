from flask import Flask
import secrets

# Global variables
bot = None
app = None

def create_flask_app():
    global app
    if not app:
        app = Flask(__name__)
        # 不再需要在这里生成 secret_key，已经从 Config 载入
    return app

def get_bot():
    global bot
    return bot

def init_bot(discord_bot):
    global bot
    bot = discord_bot

# Queue for updates
update_queue = []

def queue_update(update):
    update_queue.append(update)