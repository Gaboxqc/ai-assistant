// frontend/src/hooks/useVoiceRecorder.ts
import { useState, useRef, useCallback } from "react";

export type RecorderState =
  | "idle"
  | "recording"
  |  "listening"
  | "processing"
  | "speaking"
  | "error";

export function useVoiceRecorder() {
  const [state, setState] = useState<RecorderState>("idle");
  const [error, setError] = useState<string | null>(null);
  const mediaRecorder = useRef<MediaRecorder | null>(null);
  const audioChunks = useRef<BlobPart[]>([]);
  const stream = useRef<MediaStream | null>(null);

  const startRecording = useCallback(async () => {
    try {
      setError(null);
      stream.current = await navigator.mediaDevices.getUserMedia({
        audio: {
          channelCount: 1,
          sampleRate: 16000,   // Whisper prefers 16kHz
          echoCancellation: true,
          noiseSuppression: true,
        },
      });

      audioChunks.current = [];
      mediaRecorder.current = new MediaRecorder(stream.current, {
        mimeType: "audio/webm;codecs=opus",
      });

      mediaRecorder.current.ondataavailable = (e) => {
        if (e.data.size > 0) audioChunks.current.push(e.data);
      };

      mediaRecorder.current.start(100);
      setState("recording");
    } catch (err) {
      setError("Micrófono no disponible~nya 🎤");
      setState("error");
    }
  }, []);

  const stopRecording = useCallback((): Promise<Blob> => {
    return new Promise((resolve, reject) => {
      if (!mediaRecorder.current) {
        reject(new Error("No recorder active"));
        return;
      }

      mediaRecorder.current.onstop = () => {
        const blob = new Blob(audioChunks.current, { type: "audio/webm" });
        stream.current?.getTracks().forEach((t) => t.stop());
        resolve(blob);
      };

      mediaRecorder.current.stop();
    });
  }, []);

  return { state, setState, error, setError, startRecording, stopRecording };
}