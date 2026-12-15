import threading

# Whisper e XTTS dividem a mesma placa de vídeo
GPU_LOCK = threading.Lock()
