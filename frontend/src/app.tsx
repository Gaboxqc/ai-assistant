import { useCallback } from "react";
import { OrbVisualizer } from "./components/OrbVisualizer";
import { TranscriptDisplay } from "./components/TranscriptDisplay";
import { useVoiceSocket } from "./hooks/useVoiceSocket";

export default function App() {
  const {
    state,
    transcription,
    speech,
    actionMessage,
    isConnected,
    startListening,
    stopListening,
  } = useVoiceSocket();

  const handleOrbClick = useCallback(() => {
    if (state === "idle") startListening();
    else if (state === "recording") stopListening();
  }, [state, startListening, stopListening]);

  return (
    <div style={{
      width: "100vw",
      height: "100vh",
      display: "flex",
      flexDirection: "column",
      alignItems: "center",
      justifyContent: "center",
      gap: "2.5rem",
      background: "radial-gradient(ellipse at center, #0d0d1a 0%, #0a0a0f 100%)",
      position: "fixed",
      top: 0,
      left: 0,
    }}>

      {/* Header */}
      <div style={{ textAlign: "center" }}>
        <h1 style={{ color: "#ff6eb4", fontSize: "1.5rem", fontWeight: "bold" }}>
          桜ちゃん
        </h1>
        <p style={{ color: "#6b7280", fontSize: "0.75rem", letterSpacing: "0.2em" }}>
          SAKURA-CHAN ASSISTANT
        </p>
      </div>

      {/* Connection dot */}
      <div style={{ position: "absolute", top: 16, right: 16, display: "flex", alignItems: "center", gap: 8 }}>
        <div style={{
          width: 8, height: 8, borderRadius: "50%",
          background: isConnected ? "#34d399" : "#ef4444"
        }} />
        <span style={{ color: "#6b7280", fontSize: "0.75rem" }}>
          {isConnected ? "online" : "offline"}
        </span>
      </div>

      {/* Orb */}
      <div onClick={handleOrbClick} style={{ cursor: "pointer" }}>
        <OrbVisualizer state={state} />
      </div>

      {/* Transcript */}
      <TranscriptDisplay
        transcription={transcription}
        speech={speech}
        actionMessage={actionMessage}
      />

      {/* Hint */}
      <div style={{ position: "absolute", bottom: 24, textAlign: "center" }}>
        {state === "idle" && isConnected && (
          <p style={{ color: "#374151", fontSize: "0.75rem" }}>
            Haz clic en el orbe para hablar 🌸
          </p>
        )}
        {!isConnected && (
          <p style={{ color: "#f87171", fontSize: "0.75rem" }}>
            Conectando al backend...
          </p>
        )}
      </div>
    </div>
  );
}