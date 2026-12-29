"use client";

import { useRouter } from "next/navigation";
import { storeVoiceAgentCommand, VOICE_RESPONSE_EVENT } from "@/lib/voice-command";

import { useCallback, useEffect, useRef, useState } from "react";
import { motion } from "framer-motion";
import { Mic, MicOff } from "lucide-react";
import { api, getAccessToken } from "@/lib/api";
import styles from "./voice-assistant.module.css";

type VoiceResponse = {
  transcription: {
    text: string;
    language: string;
    language_probability: number;
  };
  assistant_message: {
    content: string;
  };
  orchestration?: {
    handled: boolean;
    kind: string;
    target: string | null;
    navigate_to: string | null;
    spoken_response: string | null;
    requires_confirmation: boolean;
    confirmation_id?: string | null;
    confirmation_status?: string | null;
    tool_name?: string | null;
    tool_result?: unknown;
  };

};

type ConversationResponse = {
  id: string;
};

type VoiceStatus = "off" | "listening" | "processing" | "speaking";

const CONVERSATION_KEY = "omniai_voice_conversation_id";
const CONFIRMATION_KEY = "omniai_voice_confirmation_id";
const SILENCE_DURATION = 800;
const MAX_SEGMENT_DURATION = 20000;
const VOICE_THRESHOLD = 0.018;

export function VoiceAssistant() {
  const router = useRouter();
  const [enabled, setEnabled] = useState(false);
  const [status, setStatus] = useState<VoiceStatus>("off");
  const [requesting, setRequesting] = useState(false);
  const [error, setError] = useState("");

  const enabledRef = useRef(false);
  const streamRef = useRef<MediaStream | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const audioContextRef = useRef<AudioContext | null>(null);
  const animationRef = useRef<number | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const discardRef = useRef(false);
  const chunksRef = useRef<Blob[]>([]);
  const startingRef = useRef(false);

  const stopMonitor = useCallback(() => {
    if (animationRef.current !== null) {
      cancelAnimationFrame(animationRef.current);
      animationRef.current = null;
    }

    const context = audioContextRef.current;
    audioContextRef.current = null;

    if (context && context.state !== "closed") {
      void context.close().catch(() => undefined);
    }
  }, []);

  const stopEverything = useCallback(() => {
    enabledRef.current = false;
    setEnabled(false);
    setStatus("off");

    discardRef.current = true;
    abortRef.current?.abort();
    abortRef.current = null;

    window.speechSynthesis?.cancel();

    stopMonitor();

    const recorder = recorderRef.current;
    recorderRef.current = null;

    if (recorder && recorder.state !== "inactive") {
      recorder.stop();
    }

    streamRef.current?.getTracks().forEach((track) => track.stop());
    streamRef.current = null;
    chunksRef.current = [];
    startingRef.current = false;
  }, [stopMonitor]);

  const speak = useCallback(
    (text: string) => {
      if (!enabledRef.current) return;

      if (!("speechSynthesis" in window)) {
        setError("Speech output is not supported by this browser.");
        setStatus("listening");
        return;
      }

      window.speechSynthesis.cancel();

      const utterance = new SpeechSynthesisUtterance(text);
      utterance.lang = "fa-IR";
      utterance.rate = 1;
      utterance.pitch = 1;

      utterance.onstart = () => {
        if (enabledRef.current) setStatus("speaking");
      };

      utterance.onend = () => {
        if (enabledRef.current) {
          setStatus("listening");
          window.setTimeout(() => {
            if (enabledRef.current) beginSegmentRef.current?.();
          }, 250);
        }
      };

      utterance.onerror = () => {
        if (enabledRef.current) {
          setError("Speech playback failed. Check browser voice settings.");
          setStatus("listening");
          beginSegmentRef.current?.();
        }
      };

      window.speechSynthesis.speak(utterance);
    },
    [],
  );

  const processAudio = useCallback(
    async (blob: Blob) => {
      if (!enabledRef.current || blob.size === 0) return;

      setStatus("processing");
      discardRef.current = false;

      try {
        let conversationId = localStorage.getItem(CONVERSATION_KEY);

        if (!conversationId) {
          const conversation = await api<ConversationResponse>(
            "/ai/conversations/",
            {
              method: "POST",
              body: JSON.stringify({ title: "Voice Assistant" }),
            },
          );

          conversationId = conversation.id;
          localStorage.setItem(CONVERSATION_KEY, conversationId);
        }

        if (!enabledRef.current) return;

        const formData = new FormData();
        formData.append("audio", blob, "voice-command.webm");

        const pendingConfirmationId = localStorage.getItem(
          CONFIRMATION_KEY,
        );

        if (pendingConfirmationId) {
          formData.append("confirmation_id", pendingConfirmationId);
        }
        const controller = new AbortController();
        abortRef.current = controller;

        const result = await api<VoiceResponse>(
          `/ai/conversations/${conversationId}/voice/`,
          {
            method: "POST",
            body: formData,
            signal: controller.signal,
          },
        );
        const orchestration = result.orchestration;

        abortRef.current = null;

        if (!enabledRef.current) return;

        if (orchestration?.kind === "confirmation_required") {
          const confirmationId = orchestration.confirmation_id;

          if (confirmationId) {
            localStorage.setItem(CONFIRMATION_KEY, confirmationId);
          }

          speak(
            orchestration.spoken_response ||
              "برای ادامه، لطفاً تأیید یا لغو را اعلام کنید.",
          );
          return;
        }

        if (orchestration?.kind === "confirmation_pending") {
          speak(
            orchestration.spoken_response ||
              "لطفاً تأیید یا لغو را واضح بیان کنید.",
          );
          return;
        }

        if (
          orchestration?.kind === "confirmation_result" ||
          orchestration?.kind === "confirmation_error"
        ) {
          localStorage.removeItem(CONFIRMATION_KEY);

          speak(
            orchestration.spoken_response ||
              "وضعیت درخواست تأیید دریافت شد.",
          );
          return;
        }

        if (orchestration?.handled) {
          const responseText =
            orchestration.spoken_response ||
            result.assistant_message?.content ||
            "فرمان شما پردازش شد.";

          speak(responseText);

          if (orchestration.navigate_to) {
            router.push(orchestration.navigate_to);
          }

          return;
        }
    if (
      orchestration?.navigate_to &&
      (
        orchestration.kind === "navigation" ||
        (
          orchestration.target !== "coding" &&
          orchestration.target !== "creative_studio"
        )
      )
    ) {
      speak(
        orchestration.spoken_response ||
        "در حال باز کردن بخش موردنظر هستم."
      );
      router.push(orchestration.navigate_to);
      return;
    }


        abortRef.current = null;

        if (!enabledRef.current) return;

        const transcript = result.transcription?.text?.trim() || "";
        const normalized = transcript.replace(/\s+/g, " ").trim();

        const hasAny = (terms: string[]) =>
          terms.some((term) => normalized.includes(term));

        const navigationWords = [
          "\u0628\u0631\u0648",
          "\u0628\u0627\u0632 \u06a9\u0646",
          "\u0648\u0627\u0631\u062f \u0634\u0648",
          "\u0635\u0641\u062d\u0647",
          "\u0628\u0631\u0648 \u062a\u0648\u06cc",
          "\u0628\u0631\u0648 \u0628\u0647",
        ];

        const actionWords = [
          "\u0628\u0633\u0627\u0632",
          "\u0627\u06cc\u062c\u0627\u062f \u06a9\u0646",
          "\u062a\u0648\u0644\u06cc\u062f \u06a9\u0646",
          "\u062f\u0631\u0633\u062a \u06a9\u0646",
          "\u0637\u0631\u0627\u062d\u06cc \u06a9\u0646",
          "\u0627\u062c\u0631\u0627 \u06a9\u0646",
          "\u062a\u0628\u062f\u06cc\u0644 \u06a9\u0646",
          "\u0628\u0646\u0648\u06cc\u0633",
          "\u0628\u0631\u0631\u0633\u06cc \u06a9\u0646",
          "\u062a\u062d\u0642\u06cc\u0642 \u06a9\u0646",
        ];

        const isNavigationOnly =
          hasAny(navigationWords) && !hasAny(actionWords);

        const wantsCoding = hasAny([
          "\u06a9\u062f\u06cc\u0646\u06af",
          "\u06a9\u062f\u0646\u0648\u06cc\u0633\u06cc",
          "\u067e\u0627\u06cc\u062a\u0648\u0646",
          "\u0645\u0627\u0634\u06cc\u0646 \u062d\u0633\u0627\u0628",
          "\u067e\u0631\u0648\u0698\u0647 \u06a9\u062f",
          "\u0627\u067e\u0644\u06cc\u06a9\u06cc\u0634\u0646",
          "coding agent",
        ]);

        const wantsStudio = hasAny([
          "\u06a9\u0631\u06cc\u062a\u06cc\u0648 \u0627\u0633\u062a\u0648\u062f\u06cc\u0648",
          "creative studio",
          "\u062a\u0635\u0648\u06cc\u0631",
          "\u0639\u06a9\u0633",
          "\u0633\u0646\u062f",
          "\u0641\u0627\u06cc\u0644",
          "\u067e\u06cc \u062f\u06cc \u0627\u0641",
          "pdf",
          "\u0645\u062d\u062a\u0648\u0627",
        ]);

        const buildIntent = hasAny(actionWords);

        if (wantsCoding && !isNavigationOnly && buildIntent) {
          storeVoiceAgentCommand({
            target: "coding",
            prompt: normalized,
          });
          setError("");
          speak("\u0641\u0631\u0645\u0627\u0646 \u062f\u0631\u06cc\u0627\u0641\u062a \u0634\u062f. \u062f\u0631 \u062d\u0627\u0644 \u0627\u0646\u062a\u0642\u0627\u0644 \u0628\u0647 \u06a9\u062f\u06cc\u0646\u06af \u0627\u062c\u0646\u062a \u0647\u0633\u062a\u0645.");
          router.push("/agents/coding");
          return;
        }

        if (wantsStudio && buildIntent && !isNavigationOnly) {
          const tool =
            hasAny(["\u062a\u0635\u0648\u06cc\u0631", "\u0639\u06a9\u0633"]) ? "image" :
            hasAny(["\u0633\u0646\u062f", "\u0641\u0627\u06cc\u0644"]) ? "document" :
            hasAny(["pdf", "\u067e\u06cc \u062f\u06cc \u0627\u0641"]) ? "pdf" : null;

          const mode = hasAny([
            "\u062a\u062d\u0642\u06cc\u0642",
            "\u062c\u0633\u062a\u062c\u0648",
            "\u0628\u0631\u0631\u0633\u06cc",
          ]) ? "research" : "content";

          storeVoiceAgentCommand({
            target: "creative-studio",
            prompt: normalized,
            mode,
            tool,
          });
          setError("");
          speak("\u0641\u0631\u0645\u0627\u0646 \u062f\u0631\u06cc\u0627\u0641\u062a \u0634\u062f. \u062f\u0631 \u062d\u0627\u0644 \u0627\u0646\u062a\u0642\u0627\u0644 \u0628\u0647 \u06a9\u0631\u06cc\u062a\u06cc\u0648 \u0627\u0633\u062a\u0648\u062f\u06cc\u0648 \u0647\u0633\u062a\u0645.");
          router.push("/agents/creative-studio");
          return;
        }

        if (isNavigationOnly) {
          if (wantsCoding) {
            speak("\u062f\u0631 \u062d\u0627\u0644 \u0628\u0627\u0632 \u06a9\u0631\u062f\u0646 \u06a9\u062f\u06cc\u0646\u06af \u0627\u062c\u0646\u062a.");
            router.push("/agents/coding");
            return;
          }

          if (wantsStudio) {
            speak("\u062f\u0631 \u062d\u0627\u0644 \u0628\u0627\u0632 \u06a9\u0631\u062f\u0646 \u06a9\u0631\u06cc\u062a\u06cc\u0648 \u0627\u0633\u062a\u0648\u062f\u06cc\u0648.");
            router.push("/agents/creative-studio");
            return;
          }
        }

        const answer = result.assistant_message?.content?.trim();

        if (answer) {
          setError("");
          speak(answer);
        } else {
          setError("The assistant returned an empty response.");
          setStatus("listening");
          beginSegmentRef.current?.();
        }
      } catch (err) {
        if (!enabledRef.current) return;

        if (err instanceof Error && err.name === "AbortError") return;

        const message =
          err instanceof Error ? err.message : "Voice request failed.";

        if (message.includes("Conversation not found")) {
          localStorage.removeItem(CONVERSATION_KEY);
          setError("Voice session expired. Please try again.");
        } else {
          setError(message);
        }

        setStatus("listening");
        window.setTimeout(() => {
          if (enabledRef.current) beginSegmentRef.current?.();
        }, 1000);
      }
    },
    [speak],
  );

  const beginSegmentRef = useRef<(() => void) | null>(null);

  const beginSegment = useCallback(() => {
    if (
      !enabledRef.current ||
      !streamRef.current ||
      startingRef.current ||
      recorderRef.current
    ) {
      return;
    }

    startingRef.current = true;
    discardRef.current = false;
    chunksRef.current = [];

    try {
      const context = new AudioContext();

      if (context.state === "suspended") {
        void context.resume().catch(() => undefined);
      }
      audioContextRef.current = context;

      const source = context.createMediaStreamSource(streamRef.current);
      const analyser = context.createAnalyser();
      analyser.fftSize = 1024;
      source.connect(analyser);

      const mimeType = [
        "audio/webm;codecs=opus",
        "audio/webm",
        "audio/ogg;codecs=opus",
      ].find((type) => MediaRecorder.isTypeSupported(type));

      const recorder = mimeType
        ? new MediaRecorder(streamRef.current, { mimeType })
        : new MediaRecorder(streamRef.current);

      recorderRef.current = recorder;

      recorder.ondataavailable = (event) => {
        if (event.data.size > 0) chunksRef.current.push(event.data);
      };

      recorder.onstop = () => {
        recorderRef.current = null;
        startingRef.current = false;

        const shouldDiscard = discardRef.current;
        const blob = new Blob(chunksRef.current, {
          type: recorder.mimeType || "audio/webm",
        });

        chunksRef.current = [];

        if (shouldDiscard || !enabledRef.current) return;

        void processAudio(blob);
      };

      recorder.start(250);
      setStatus("listening");

      const samples = new Uint8Array(analyser.fftSize);
      let speechStarted = false;
      let speechStartTime = 0;
      let lastVoiceTime = 0;

      const monitor = () => {
        if (!enabledRef.current || recorder.state !== "recording") return;

        analyser.getByteTimeDomainData(samples);

        let sum = 0;
        for (const sample of samples) {
          const normalized = (sample - 128) / 128;
          sum += normalized * normalized;
        }

        const rms = Math.sqrt(sum / samples.length);
        const now = performance.now();

        if (rms > VOICE_THRESHOLD) {
          if (!speechStarted) {
            speechStarted = true;
            speechStartTime = now;
          }
          lastVoiceTime = now;
        }

        if (
          speechStarted &&
          (now - lastVoiceTime > SILENCE_DURATION ||
            now - speechStartTime > MAX_SEGMENT_DURATION)
        ) {
          stopMonitor();
          recorder.stop();
          return;
        }

        animationRef.current = requestAnimationFrame(monitor);
      };

      animationRef.current = requestAnimationFrame(monitor);

      startingRef.current = false;
    } catch {
      startingRef.current = false;
      stopMonitor();
      setError("Could not start audio recording.");
      setStatus("listening");
    }
  }, [processAudio, stopMonitor]);

  useEffect(() => {
    beginSegmentRef.current = beginSegment;
  }, [beginSegment]);

  useEffect(() => {
    const handleVoiceResponse = (event: Event) => {
      const detail = (event as CustomEvent<{ text?: string }>).detail;
      if (detail?.text) speak(detail.text);
    };

    window.addEventListener(VOICE_RESPONSE_EVENT, handleVoiceResponse);
    return () => window.removeEventListener(VOICE_RESPONSE_EVENT, handleVoiceResponse);
  }, [speak]);

  const toggleMicrophone = async () => {
    setError("");

    if (enabledRef.current) {
      stopEverything();
      return;
    }

    if (!getAccessToken()) {
      setError("Please sign in before using Voice Assistant.");
      return;
    }

    if (!navigator.mediaDevices?.getUserMedia) {
      setError("Microphone access requires HTTPS or localhost.");
      return;
    }

    setRequesting(true);

    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: {
          echoCancellation: true,
          noiseSuppression: true,
          autoGainControl: true,
        },
        video: false,
      });

      streamRef.current = stream;
      enabledRef.current = true;
      setEnabled(true);
      setStatus("listening");

      beginSegmentRef.current?.();
    } catch (err) {
      const mediaError = err instanceof Error ? err.name : "";

      setError(
        mediaError === "NotAllowedError"
          ? "Microphone permission denied."
          : mediaError === "NotFoundError"
            ? "No microphone was found."
            : "Could not activate the microphone.",
      );
    } finally {
      setRequesting(false);
    }
  };

  useEffect(() => {
    return () => {
      enabledRef.current = false;
      abortRef.current?.abort();
      window.speechSynthesis?.cancel();
      stopMonitor();

      const recorder = recorderRef.current;
      if (recorder && recorder.state !== "inactive") {
        recorder.stop();
      }

      streamRef.current?.getTracks().forEach((track) => track.stop());
    };
  }, [stopMonitor]);

  const statusLabel = {
    off: "Microphone OFF",
    listening: "Listening",
    processing: "Processing voice command",
    speaking: "Speaking",
  }[status];

  return (
    <div className={styles.root}>
      <motion.button
        type="button"
        className={`${styles.launcher} ${enabled ? styles.enabled : ""} ${
          status === "processing" ? styles.processing : ""
        } ${status === "speaking" ? styles.speaking : ""}`}
        onClick={toggleMicrophone}
        whileHover={{ scale: 1.06 }}
        whileTap={{ scale: 0.94 }}
        disabled={requesting}
        aria-label={enabled ? "Turn microphone off" : "Turn microphone on"}
        aria-pressed={enabled}
        title={error || statusLabel}
      >
        <span className={styles.launcherGlow} />
        {enabled ? <Mic size={24} /> : <MicOff size={24} />}
        <span className={styles.statusDot} />
      </motion.button>
    </div>
  );
}

