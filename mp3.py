import os
import time
import threading
import datetime
import winsound
import keyboard
import numpy as np
import soundcard as sc
import soundfile as sf
import static_ffmpeg
from pydub import AudioSegment

static_ffmpeg.add_paths()

HOTKEY = "F9"
EXIT_KEY = "esc"
SAMPLE_RATE = 44100
BLOCK_SIZE = 4096
MIC_GAIN = 1.2
SYS_GAIN = 1.0


class HotkeyAudioRecorder:
    def __init__(self):
        self.recording = False
        self.processing = False
        self.mic_frames = []
        self.sys_frames = []
        self.start_timestamp = None
        self.t_mic = None
        self.t_sys = None

    def _record_mic(self, mic):
        with mic.recorder(samplerate=SAMPLE_RATE, channels=1, blocksize=BLOCK_SIZE) as rec:
            while self.recording:
                data = rec.record(numframes=BLOCK_SIZE)
                self.mic_frames.append(data.flatten())

    def _record_system(self, loopback):
        with loopback.recorder(samplerate=SAMPLE_RATE, channels=2, blocksize=BLOCK_SIZE) as rec:
            while self.recording:
                data = rec.record(numframes=BLOCK_SIZE)
                mono_data = np.mean(data, axis=1)
                self.sys_frames.append(mono_data)

    def toggle_recording(self):
        if self.processing:
            print("[!] Подождите, идет сохранение предыдущего файла...")
            return

        if not self.recording:
            self.start()
        else:
            threading.Thread(target=self.stop_and_save, daemon=True).start()

    def start(self):
        self.mic_frames = []
        self.sys_frames = []

        default_mic = sc.default_microphone()
        default_speaker = sc.default_speaker()
        loopback_mic = sc.get_microphone(id=str(default_speaker.name), include_loopback=True)

        self.recording = True
        self.start_timestamp = datetime.datetime.now()

        self.t_mic = threading.Thread(target=self._record_mic, args=(default_mic,))
        self.t_sys = threading.Thread(target=self._record_system, args=(loopback_mic,))

        self.t_mic.start()
        self.t_sys.start()

        winsound.Beep(800, 150)
        winsound.Beep(1100, 150)
        print(f"\n[REC] Запись пошла ({self.start_timestamp.strftime('%H:%M:%S')}). Нажмите {HOTKEY} для остановки.")

    def stop_and_save(self):
        self.recording = False
        self.processing = True

        winsound.Beep(1100, 150)
        winsound.Beep(600, 200)
        print("\n[STOP] Остановка и формирование MP3...")

        self.t_mic.join()
        self.t_sys.join()

        if not self.mic_frames or not self.sys_frames:
            print("[!] Ошибка: аудиопоток пуст.")
            self.processing = False
            return

        mic_audio = np.concatenate(self.mic_frames) * MIC_GAIN
        sys_audio = np.concatenate(self.sys_frames) * SYS_GAIN

        min_len = min(len(mic_audio), len(sys_audio))
        mic_audio = mic_audio[:min_len]
        sys_audio = sys_audio[:min_len]

        mixed = mic_audio + sys_audio
        max_val = np.max(np.abs(mixed))
        if max_val > 1.0:
            mixed = mixed / max_val

        base_name = self.start_timestamp.strftime("record_%Y-%m-%d_%H-%M-%S")
        temp_wav = f"{base_name}_temp.wav"
        output_mp3 = f"{base_name}.mp3"

        sf.write(temp_wav, mixed, SAMPLE_RATE)

        audio_seg = AudioSegment.from_wav(temp_wav)
        audio_seg.export(output_mp3, format="mp3", bitrate="192k")

        if os.path.exists(temp_wav):
            os.remove(temp_wav)

        print(f"[OK] Сохранено: {output_mp3}")
        print(f"Ожидание нажатия {HOTKEY} для новой записи...")
        self.processing = False


if __name__ == "__main__":
    recorder = HotkeyAudioRecorder()
    keyboard.add_hotkey(HOTKEY, recorder.toggle_recording)

    print(f"Программа готова. Нажмите [{HOTKEY}] для старта/остановки записи.")
    print(f"Для выхода из программы зажмите [Ctrl + C] в консоли или нажмите [{EXIT_KEY}].")

    keyboard.wait(EXIT_KEY)
