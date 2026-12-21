import asyncio
import base64
import logging
import os
import subprocess
from typing import Optional
import httpx
from src.config.settings import settings

logger = logging.getLogger(__name__)


class AudioListenerService:
    """
    Сервис прослушивания системного аудио (Type what you hear)
    Записывает воспроизводимый в браузере звук динамиков через PipeWire sink monitor
    и транскрибирует через Gemini Audio API.
    """
    def __init__(self):
        self.api_key = settings.llm_api_key
        self.model = settings.llm_model or "gemini-3.5-flash-lite"
        self._target_sink = "alsa_output.pci-0000_00_1f.3-platform-skl_hda_dsp_generic.HiFi__hw_sofhdadsp__sink.monitor"

    async def record_audio(self, duration_sec: float = 4.0, output_path: str = "/tmp/duo_audio.wav") -> bool:
        """
        Записывает системный звук динамиков через pw-record
        """
        try:
            cmd = [
                "pw-record",
                "--target", self._target_sink,
                "--rate", "16000",
                "--channels", "1",
                output_path
            ]
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL
            )
            await asyncio.sleep(duration_sec)
            proc.terminate()
            try:
                await asyncio.wait_for(proc.wait(), timeout=1.0)
            except asyncio.TimeoutError:
                proc.kill()

            return os.path.exists(output_path) and os.path.getsize(output_path) > 1000
        except Exception as e:
            logger.error(f"Ошибка при записи аудио: {e}")
            return False

    async def transcribe_audio(self, audio_path: str = "/tmp/duo_audio.wav") -> Optional[str]:
        """
        Отправляет аудиофайл в Gemini API для высокоточного распознавания английской речи
        """
        try:
            with open(audio_path, "rb") as f:
                audio_b64 = base64.b64encode(f.read()).decode("utf-8")

            url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
            prompt = (
                "Listen to this English audio clip from a test and transcribe the exact sentence spoken. "
                "Output ONLY the transcribed sentence with proper punctuation and capitalization, nothing else."
            )
            payload = {
                "contents": [{
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": "audio/wav", "data": audio_b64}}
                    ]
                }],
                "generationConfig": {
                    "temperature": 0.0,
                    "maxOutputTokens": 200
                }
            }

            async with httpx.AsyncClient(timeout=20.0, verify=settings.ssl_verify) as client:
                res = await client.post(url, json=payload)
                res.raise_for_status()
                data = res.json()

            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts).strip()
                # Убираем кавычки, если модель обернула в них
                if text.startswith('"') and text.endswith('"'):
                    text = text[1:-1].strip()
                return text

        except Exception as e:
            logger.error(f"Ошибка транскрибации аудио: {e}")

        return None

    async def transcribe_and_answer_questions(self, screenshot_b64: str, audio_path: str = "/tmp/duo_audio.wav") -> Optional[dict]:
        """
        Анализирует прослушанный аудио-сценарий вместе со скриншотом вопросов
        и возвращает ответы на каждый вопрос в формате JSON: { "answers": [{"box_2d": [...], "text": "..."}] }
        """
        try:
            with open(audio_path, "rb") as f:
                audio_b64 = base64.b64encode(f.read()).decode("utf-8")

            url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model}:generateContent?key={self.api_key}"
            prompt = """Внимательно прослушай английский аудио-сценарий (диалог или историю) и посмотри на скриншот с вопросами.
Для каждого открытого вопроса на экране сформулируй точный ответ из услышанного сценария.
Вставь только те слова, которые нужны в пропуске (например, если написано 'I want to work as _______', напиши только название должности).

ФОРМАТ JSON:
{
  "answers": [
    {
      "box_2d": [ymin, xmin, ymax, xmax],
      "text": "sales manager",
      "reasoning": "ответ на вопрос 1"
    }
  ]
}
Укажи box_2d поля ввода для каждого ответа.
"""
            payload = {
                "contents": [{
                    "parts": [
                        {"text": prompt},
                        {"inline_data": {"mime_type": "audio/wav", "data": audio_b64}},
                        {"inline_data": {"mime_type": "image/jpeg", "data": screenshot_b64}}
                    ]
                }],
                "generationConfig": {
                    "temperature": 0.1,
                    "maxOutputTokens": 1024,
                    "response_mime_type": "application/json"
                }
            }

            async with httpx.AsyncClient(timeout=30.0, verify=settings.ssl_verify) as client:
                res = await client.post(url, json=payload)
                res.raise_for_status()
                data = res.json()

            candidates = data.get("candidates", [])
            if candidates:
                parts = candidates[0].get("content", {}).get("parts", [])
                text = "".join(p.get("text", "") for p in parts).strip()
                import json
                return json.loads(text)

        except Exception as e:
            logger.error(f"Ошибка ответа на вопросы по сценарию: {e}")

        return None

