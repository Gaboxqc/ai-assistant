// frontend/src/App.tsx
import {useState, useEffect, useCallback, useRef} from "react";
import {OrbVisualizer} from "./components/OrbVisualizer";
import {TranscriptDisplay} from "./components/TranscriptDisplay";
import {useVoiceRecorder} from "./hooks/useVoicerRecorder";
import {sendVoiceCommand, fetchSpeechAudio, checkHealth} from "./api/sakura";

export default function App() {
    const {state, setState, error, setError, startRecording, stopRecording} =
        useVoiceRecorder();

    const [transcription, setTranscription] = useState("");
    const [speech, setSpeech] = useState("");
    const [actionMessage, setActionMessage] = useState("");
    const [backendOnline, setBackendOnline] = useState(false);
    const isRecording = useRef(false);

    // Check backend health on mount
    useEffect(() => {
        const check = async () => {
            const ok = await checkHealth();
            setBackendOnline(ok);
            if (!ok) setError("Backend offline — inicia uvicorn~nya");
        };
        check();
        const interval = setInterval(check, 10000);
        return () => clearInterval(interval);
    }, []);

    const playAudio = useCallback(async (text: string) => {
        try {
            setState("speaking");
            const blob = await fetchSpeechAudio(text);
            const url = URL.createObjectURL(blob);
            const audio = new Audio(url);
            audio.onended = () => {
                URL.revokeObjectURL(url);
                setState("idle");
            };
            audio.onerror = () => setState("idle");
            await audio.play();
        } catch {
            setState("idle");
        }
    }, [setState]);

    const handleOrbPress = useCallback(async () => {
        if (!backendOnline) return;

        // START recording
        if (state === "idle") {
            isRecording.current = true;
            await startRecording();
            return;
        }

        // STOP recording → process
        if (state === "recording") {
            isRecording.current = false;
            setState("processing");
            setTranscription("");
            setSpeech("");
            setActionMessage("");

            try {
                const audioBlob = await stopRecording();
                const result = await sendVoiceCommand(audioBlob);

                setTranscription(result.transcription);
                setSpeech(result.speech);
                setActionMessage(result.execution.message);

                // Play Sakura's voice response
                if (result.speech) {
                    await playAudio(result.speech);
                } else {
                    setState("idle");
                }

            } catch (err: any) {
                setError(err.message || "Error desconocido~");
                setState("error");
                setTimeout(() => setState("idle"), 3000);
            }
        }
    }, [state, backendOnline, startRecording, stopRecording, setState, playAudio]);

    return (
        <div
            className="flex flex-col items-center justify-center"
            style={{
                width: "100vw",
                height: "100vh",
                gap: "2.5rem",
                background: "radial-gradient(ellipse at center, #0d0d1a 0%, #0a0a0f 100%)",
            }}
        >
            {/* Header */}
            <div className="text-center space-y-1">
                <h1
                    className="text-2xl font-bold tracking-wide"
                    style={{color: "#ff6eb4"}}
                >
                    桜ちゃん
                </h1>
                <p className="text-xs text-gray-500 tracking-widest uppercase">
                    Sakura-chan Assistant
                </p>
            </div>

            {/* Backend status dot */}
            <div className="absolute top-4 right-4 flex items-center gap-2">
                <div
                    className="w-2 h-2 rounded-full"
                    style={{background: backendOnline ? "#34d399" : "#ef4444"}}
                />
                <span className="text-xs text-gray-600">
          {backendOnline ? "online" : "offline"}
        </span>
            </div>

            {/* Main orb — click to talk */}
            <div onClick={handleOrbPress}>
                <OrbVisualizer state={state}/>
            </div>

            {/* Transcript display */}
            <TranscriptDisplay
                transcription={transcription}
                speech={speech}
                actionMessage={actionMessage}
            />

            {/* Error display */}
            {error && (
                <p className="text-xs text-red-400 absolute bottom-6">{error}</p>
            )}

            {/* Hint */}
            {state === "idle" && !error && (
                <p className="text-xs text-gray-700 absolute bottom-6">
                    Haz clic en el orbe para hablar 🌸
                </p>
            )}
        </div>
    );
}