// frontend/src/hooks/useVoiceSocket.ts
import {useState, useRef, useCallback, useEffect} from "react";
import {RecorderState} from "./useVoiceRecorder.ts";

const WS_URL = "ws://localhost:8000/ws";
const CHUNK_INTERVAL_MS = 100;

export function useVoiceSocket() {
    const [state, setState] = useState<RecorderState>("idle");
    const [transcription, setTranscription] = useState("");
    const [speech, setSpeech] = useState("");
    const [actionMessage, setActionMessage] = useState("");
    const [isConnected, setIsConnected] = useState(false);

    const ws = useRef<WebSocket | null>(null);
    const mediaRecorder = useRef<MediaRecorder | null>(null);
    const stream = useRef<MediaStream | null>(null);
    // @ts-ignore
    const reconnectTimer = useRef<ReturnType<typeof setTimeout>>();

    const [isMuted, setIsMuted] = useState(false);
    const currentAudio = useRef<HTMLAudioElement | null>(null);

    const toggleMute = useCallback(() => {
        setIsMuted(prev => {
            const next = !prev;
            if (next && currentAudio.current) {
                currentAudio.current.pause();
                setState("idle");
            }
            return next;
        });
    }, []);

    // ── WebSocket ─────────────────────────────────────────────────────────────

    const connect = useCallback(() => {
        if (ws.current?.readyState === WebSocket.OPEN) return;

        ws.current = new WebSocket(WS_URL);

        ws.current.onopen = () => {
            setIsConnected(true);
            console.log("🌸 WS connected");
        };

        ws.current.onclose = () => {
            setIsConnected(false);
            setState("idle");
            reconnectTimer.current = setTimeout(connect, 3000);
        };

        ws.current.onerror = (e) => console.error("WS error:", e);

        ws.current.onmessage = async (event) => {
            try {
                const msg = JSON.parse(event.data);
                console.log("WS msg:", msg);

                switch (msg.type) {
                    case "state":
                        setState((msg.state as RecorderState) || "idle");
                        break;
                    case "transcript":
                        setTranscription(msg.text || "");
                        break;
                    case "response":
                        setSpeech(msg.speech || "");
                        setActionMessage(msg.execution?.message || "");
                        break;
                    case "audio":
                        if (msg.data) await playBase64Audio(msg.data, msg.mime || "audio/mpeg");
                        break;
                    case "error":
                        console.error("Sakura error:", msg.message);
                        setState("error");
                        setTimeout(() => setState("idle"), 3000);
                        break;
                }
            } catch (e) {
                console.error("WS parse error:", e);
            }
        };
    }, []);

    useEffect(() => {
        connect();
        // Pre-warm mic permission
        navigator.mediaDevices.getUserMedia({audio: true})
            .then(s => s.getTracks().forEach(t => t.stop()))
            .catch(e => console.warn("Mic permission:", e));

        return () => {
            clearTimeout(reconnectTimer.current);
            ws.current?.close();
        };
    }, [connect]);

    // ── Audio playback ────────────────────────────────────────────────────────

    const playBase64Audio = async (b64: string, mime: string) => {
        if (isMuted) {
            setState("idle");
            ws.current?.send(JSON.stringify({type: "speaking_done"}));
            return;
        }
        try {
            const binary = atob(b64);
            const bytes = new Uint8Array(binary.length);
            for (let i = 0; i < binary.length; i++) bytes[i] = binary.charCodeAt(i);
            const blob = new Blob([bytes], {type: mime});
            const url = URL.createObjectURL(blob);
            const audio = new Audio(url);
            currentAudio.current = audio;
            audio.onended = () => {
                URL.revokeObjectURL(url);
                currentAudio.current = null;
                setState("idle");
                ws.current?.send(JSON.stringify({type: "speaking_done"}));
            };
            await audio.play();
        } catch (e) {
            console.error("Audio play error:", e);
            setState("idle");
        }
    };

    // ── Recording ─────────────────────────────────────────────────────────────

    const startListening = useCallback(async () => {
        console.log("🎤 startListening, state:", state, "connected:", isConnected);
        if (!isConnected || state !== "idle") return;

        try {
            stream.current = await navigator.mediaDevices.getUserMedia({
                audio: {
                    channelCount: 1, sampleRate: 16000,
                    echoCancellation: true, noiseSuppression: true
                },
            });

            ws.current?.send(JSON.stringify({type: "start_recording"}));

            mediaRecorder.current = new MediaRecorder(stream.current, {
                mimeType: "audio/webm;codecs=opus",
            });

            mediaRecorder.current.ondataavailable = async (e) => {
                if (e.data.size > 0 && ws.current?.readyState === WebSocket.OPEN) {
                    const buffer = await e.data.arrayBuffer();
                    const b64 = btoa(String.fromCharCode(...new Uint8Array(buffer)));
                    ws.current.send(JSON.stringify({type: "audio_chunk", data: b64}));
                }
            };

            mediaRecorder.current.onerror = (e) => console.error("Recorder error:", e);
            mediaRecorder.current.start(CHUNK_INTERVAL_MS);
            setState("recording");
            console.log("✅ Recording started");

        } catch (err: any) {
            console.error("❌ Mic error:", err.name, err.message);
            setState("error");
            setTimeout(() => setState("idle"), 3000);
        }
    }, [isConnected, state]);

    const stopListening = useCallback(() => {
        console.log("⏹️ stopListening");
        if (mediaRecorder.current?.state === "recording") {
            mediaRecorder.current.stop();
        }
        stream.current?.getTracks().forEach(t => t.stop());
        ws.current?.send(JSON.stringify({type: "audio_end"}));
        setState("processing");
    }, []);

    // ── Return ────────────────────────────────────────────────────────────────

    return {
        state,
        transcription,
        speech,
        actionMessage,
        isConnected,
        startListening,
        stopListening,
        isMuted,
        toggleMute
    };
}