export type VoiceAgentCommand = {
  target: "creative-studio" | "coding";
  prompt: string;
  mode?: "content" | "research";
  tool?: "image" | "document" | "pdf" | null;
  createdAt: number;
};

export const VOICE_COMMAND_KEY = "omniai_pending_agent_command";
export const VOICE_RESPONSE_EVENT = "omniai:voice-response";

export function storeVoiceAgentCommand(
  command: Omit<VoiceAgentCommand, "createdAt">,
) {
  sessionStorage.setItem(
    VOICE_COMMAND_KEY,
    JSON.stringify({ ...command, createdAt: Date.now() }),
  );
}

export function consumeVoiceAgentCommand(
  target: VoiceAgentCommand["target"],
): VoiceAgentCommand | null {
  const raw = sessionStorage.getItem(VOICE_COMMAND_KEY);
  if (!raw) return null;

  sessionStorage.removeItem(VOICE_COMMAND_KEY);

  try {
    const value = JSON.parse(raw) as VoiceAgentCommand;
    if (
      value.target !== target ||
      typeof value.prompt !== "string" ||
      !value.prompt.trim() ||
      Date.now() - value.createdAt > 120000 ||
      Date.now() < value.createdAt
    ) return null;

    return value;
  } catch {
    return null;
  }
}

export function announceVoiceResponse(text: string) {
  if (typeof window === "undefined" || !text.trim()) return;
  window.dispatchEvent(
    new CustomEvent(VOICE_RESPONSE_EVENT, { detail: { text } }),
  );
}
