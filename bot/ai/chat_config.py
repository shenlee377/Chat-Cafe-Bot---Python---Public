from __future__ import annotations

from dataclasses import dataclass


@dataclass
class ChatConfig:
    # Streaming behavior
    update_interval: float = 0.5           # seconds between edits (tuned for more responsiveness)
    word_threshold: int = 6                # words delta to trigger edit (tuned)
    min_first_len: int = 1                 # min chars before first edit
    immediate_first_update: bool = True    # push first token update immediately
    auto_continue_enabled: bool = True     # auto-continue incomplete replies
    max_stream_seconds: float = 120.0      # safety timeout for streaming
    progress_max_len: int = 1800           # max length when editing in-flight content

    # Discord constraints
    max_message_len: int = 2000
    chunk_size: int = 1950                 # reserve room for markers

    # UI/indicators
    typing_indicators: tuple[str, ...] = ("⏳ *生成中.*", "⏳ *生成中..*", "⏳ *生成中...*")
    final_indicators: tuple[str, ...] = ("🔧 *完善中.*", "🔧 *完善中..*", "🔧 *完善中...*")

    # Conversation policy
    create_thread: bool = True             # create thread when @bot in text channel
    use_embed: bool = False                # prefer text messages by default
