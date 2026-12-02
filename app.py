import os
import requests
import yt_dlp
from flask import Flask, Response, request, stream_with_context
from ytmusicapi import YTMusic

from ask_sdk_core.skill_builder import SkillBuilder
from ask_sdk_core.dispatch_components import (
    AbstractRequestHandler, AbstractExceptionHandler,
    AbstractRequestInterceptor, AbstractResponseInterceptor
)
from ask_sdk_core.utils import is_request_type, is_intent_name
from ask_sdk_model.interfaces.audioplayer import (
    PlayDirective, PlayBehavior, AudioItem, Stream, AudioItemMetadata,
    StopDirective, ClearQueueDirective, ClearBehavior
)
from flask_ask_sdk.skill_adapter import SkillAdapter

app = Flask(__name__)
ytmusic = YTMusic()

# Set PUBLIC_URL in environment (e.g. https://your-laptop.tailnet.ts.net)
PUBLIC_URL = os.environ.get("PUBLIC_URL", "").rstrip("/")
SKILL_ID = os.environ.get("ALEXA_SKILL_ID") or None

# Simple in-memory playback queue
QUEUE = []
CURRENT_INDEX = 0


def get_base_url():
    if PUBLIC_URL:
        return PUBLIC_URL
    host = request.headers.get("X-Forwarded-Host", request.host)
    return f"https://{host}"


def resolve_audio_url(video_id: str) -> dict:
    ydl_opts = {
        "format": "bestaudio[ext=m4a]/bestaudio",
        "quiet": True,
        "no_warnings": True,
    }
    cookies_path = os.path.expanduser("~/ytmusic-alexa/cookies.txt")
    if os.path.exists(cookies_path):
        ydl_opts["cookiefile"] = cookies_path

    with yt_dlp.YoutubeDL(ydl_opts) as ydl:
        info = ydl.extract_info(f"https://www.youtube.com/watch?v={video_id}", download=False)
        return {
            "url": info["url"],
            "headers": info.get("http_headers", {}),
            "ext": info.get("ext", "m4a"),
        }


def make_play_directive(track, base_url, behavior=PlayBehavior.REPLACE_ALL, expected_prev=None):
    stream_url = f"{base_url}/stream/{track['videoId']}"
    metadata = AudioItemMetadata(
        title=track.get("title", "Unknown Track"),
        subtitle=track.get("artist", "YouTube Music"),
    )
    stream = Stream(
        token=track["videoId"],
        url=stream_url,
        offset_in_milliseconds=0,
        expected_previous_token=expected_prev,
    )
    return PlayDirective(
        play_behavior=behavior,
        audio_item=AudioItem(stream=stream, metadata=metadata),
    )


class LaunchRequestHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_request_type("LaunchRequest")(handler_input)

    def handle(self, handler_input):
        return (
            handler_input.response_builder
            .speak("YouTube Music is ready. What would you like to hear?")
            .ask("Tell me a song or artist to play.")
            .response
        )


class PlayMusicIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("PlayMusicIntent")(handler_input)

    def handle(self, handler_input):
        global QUEUE, CURRENT_INDEX
        slots = handler_input.request_envelope.request.intent.slots or {}
        query_slot = slots.get("query")
        query = query_slot.value if query_slot and query_slot.value else None

        if not query:
            return (
                handler_input.response_builder
                .speak("I didn't catch what you wanted to play. Please try again.")
                .ask("What song or artist should I play?")
                .response
            )

        results = ytmusic.search(query, filter="songs", limit=10)
        if not results:
            results = ytmusic.search(query, limit=10)

        tracks = []
        for r in results:
            vid = r.get("videoId")
            if vid:
                artists = ", ".join(a["name"] for a in r.get("artists", []) if "name" in a)
                tracks.append({
                    "videoId": vid,
                    "title": r.get("title", query),
                    "artist": artists or "YouTube Music",
                })

        if not tracks:
            return (
                handler_input.response_builder
                .speak(f"Sorry, I couldn't find {query} on YouTube Music.")
                .response
            )

        QUEUE = tracks
        CURRENT_INDEX = 0
        first = QUEUE[0]
        base_url = get_base_url()

        return (
            handler_input.response_builder
            .speak(f"Playing {first['title']} by {first['artist']}.")
            .add_directive(make_play_directive(first, base_url, PlayBehavior.REPLACE_ALL))
            .set_should_end_session(True)
            .response
        )


class PlaybackNearlyFinishedHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_request_type("AudioPlayer.PlaybackNearlyFinished")(handler_input)

    def handle(self, handler_input):
        global CURRENT_INDEX
        if CURRENT_INDEX + 1 < len(QUEUE):
            CURRENT_INDEX += 1
            next_track = QUEUE[CURRENT_INDEX]
            prev_token = QUEUE[CURRENT_INDEX - 1]["videoId"]
            base_url = get_base_url()
            return (
                handler_input.response_builder
                .add_directive(
                    make_play_directive(
                        next_track, base_url, PlayBehavior.ENQUEUE, expected_prev=prev_token
                    )
                )
                .response
            )
        return handler_input.response_builder.response


class NextIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.NextIntent")(handler_input)

    def handle(self, handler_input):
        global CURRENT_INDEX
        if CURRENT_INDEX + 1 < len(QUEUE):
            CURRENT_INDEX += 1
            track = QUEUE[CURRENT_INDEX]
            return (
                handler_input.response_builder
                .add_directive(make_play_directive(track, get_base_url(), PlayBehavior.REPLACE_ALL))
                .set_should_end_session(True)
                .response
            )
        return handler_input.response_builder.speak("There are no more tracks in the queue.").response


class PreviousIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.PreviousIntent")(handler_input)

    def handle(self, handler_input):
        global CURRENT_INDEX
        if CURRENT_INDEX > 0:
            CURRENT_INDEX -= 1
            track = QUEUE[CURRENT_INDEX]
            return (
                handler_input.response_builder
                .add_directive(make_play_directive(track, get_base_url(), PlayBehavior.REPLACE_ALL))
                .set_should_end_session(True)
                .response
            )
        return handler_input.response_builder.speak("You are at the start of the queue.").response


class PauseStopIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return (
            is_intent_name("AMAZON.PauseIntent")(handler_input)
            or is_intent_name("AMAZON.StopIntent")(handler_input)
            or is_intent_name("AMAZON.CancelIntent")(handler_input)
        )

    def handle(self, handler_input):
        return (
            handler_input.response_builder
            .add_directive(StopDirective())
            .set_should_end_session(True)
            .response
        )


class ResumeIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.ResumeIntent")(handler_input)

    def handle(self, handler_input):
        if QUEUE and 0 <= CURRENT_INDEX < len(QUEUE):
            track = QUEUE[CURRENT_INDEX]
            return (
                handler_input.response_builder
                .add_directive(make_play_directive(track, get_base_url(), PlayBehavior.REPLACE_ALL))
                .set_should_end_session(True)
                .response
            )
        return handler_input.response_builder.speak("Nothing is currently queued.").response


class AudioPlayerEventHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        req_type = handler_input.request_envelope.request.object_type
        return req_type.startswith("AudioPlayer.")

    def handle(self, handler_input):
        return handler_input.response_builder.response


class CatchAllExceptionHandler(AbstractExceptionHandler):
    def can_handle(self, handler_input, exception):
        return True

    def handle(self, handler_input, exception):
        print(f"Error: {exception}")
        return (
            handler_input.response_builder
            .speak("Sorry, something went wrong playing from YouTube Music.")
            .response
        )


class HelpIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.HelpIntent")(handler_input)

    def handle(self, handler_input):
        return (
            handler_input.response_builder
            .speak("You can say, play Daft Punk, or say next, pause, or stop.")
            .ask("What would you like to hear?")
            .response
        )


class FallbackIntentHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_intent_name("AMAZON.FallbackIntent")(handler_input)

    def handle(self, handler_input):
        return (
            handler_input.response_builder
            .speak("Sorry, I didn't catch that. Tell me what song or artist to play.")
            .ask("What song or artist should I play?")
            .response
        )


class SessionEndedRequestHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return is_request_type("SessionEndedRequest")(handler_input)

    def handle(self, handler_input):
        return handler_input.response_builder.response


class SystemExceptionHandler(AbstractRequestHandler):
    def can_handle(self, handler_input):
        return handler_input.request_envelope.request.object_type == "System.ExceptionEncountered"

    def handle(self, handler_input):
        print(f"Alexa System Exception: {handler_input.request_envelope.request}")
        return handler_input.response_builder.response


class LogRequestInterceptor(AbstractRequestInterceptor):
    def process(self, handler_input):
        req = handler_input.request_envelope.request
        print(f">>> REQUEST: {req.object_type} | {getattr(req, 'intent', None)}", flush=True)


class LogResponseInterceptor(AbstractResponseInterceptor):
    def process(self, handler_input, response):
        print(f"<<< RESPONSE: {response}", flush=True)


sb = SkillBuilder()
sb.add_global_request_interceptor(LogRequestInterceptor())
sb.add_global_response_interceptor(LogResponseInterceptor())
sb.add_request_handler(LaunchRequestHandler())
sb.add_request_handler(PlayMusicIntentHandler())
sb.add_request_handler(PlaybackNearlyFinishedHandler())
sb.add_request_handler(NextIntentHandler())
sb.add_request_handler(PreviousIntentHandler())
sb.add_request_handler(PauseStopIntentHandler())
sb.add_request_handler(ResumeIntentHandler())
sb.add_request_handler(AudioPlayerEventHandler())
sb.add_request_handler(HelpIntentHandler())
sb.add_request_handler(FallbackIntentHandler())
sb.add_request_handler(SessionEndedRequestHandler())
sb.add_request_handler(SystemExceptionHandler())
sb.add_exception_handler(CatchAllExceptionHandler())

skill_adapter = SkillAdapter(skill=sb.create(), skill_id=SKILL_ID, app=app)


@app.route("/", methods=["GET"])
def health():
    return "YouTube Music Alexa Skill is running!"


@app.route("/alexa", methods=["POST"])
def alexa_webhook():
    return skill_adapter.dispatch_request()


@app.route("/stream/<video_id>", methods=["GET"])
def stream_audio(video_id):
    info = resolve_audio_url(video_id)
    req_headers = dict(info["headers"])
    if "Range" in request.headers:
        req_headers["Range"] = request.headers["Range"]

    upstream = requests.get(info["url"], headers=req_headers, stream=True, timeout=15)
    resp_headers = {}
    for h in ("Content-Type", "Content-Length", "Content-Range", "Accept-Ranges"):
        if h in upstream.headers:
            resp_headers[h] = upstream.headers[h]
    if "Content-Type" not in resp_headers:
        resp_headers["Content-Type"] = "audio/mp4"

    return Response(
        stream_with_context(upstream.iter_content(chunk_size=65536)),
        status=upstream.status_code,
        headers=resp_headers,
    )


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
