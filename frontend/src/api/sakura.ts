const BASE = "http://localhost:8000";

export type SakuraResponse = {
  transcription: string;
  speech: string;
  action: {
    type: string;
    payload: string;
  };
  execution: {
    success: boolean;
    message: string;
  };
  raw: string;
};

export async function sendVoiceCommand(
  audioBlob: Blob
): Promise<SakuraResponse> {
  const form = new FormData();
  form.append("audio", audioBlob, "recording.wav");

  const res = await fetch(`${BASE}/voice-full`, {
    method: "POST",
    body: form,
  });

  if (!res.ok) {
    const err = await res.json();
    throw new Error(err.detail || "Backend error");
  }

  return res.json();
}

export async function fetchSpeechAudio(text: string): Promise<Blob> {
  const res = await fetch(`${BASE}/speak`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ text }),
  });

  if (!res.ok) throw new Error("TTS failed");
  return res.blob();
}

export async function checkHealth(): Promise<boolean> {
  try {
    const res = await fetch(`${BASE}/health`);
    const data = await res.json();
    return data.status === "ok";
  } catch {
    return false;
  }
}