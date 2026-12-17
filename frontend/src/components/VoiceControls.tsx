"use client";

import React, { useEffect, useRef, useState } from "react";
import { Mic, MicOff, Volume2, Square } from "lucide-react";

interface VoiceControlsProps {
  onTranscript: (text: string) => void;
  textToRead?: string;
}

interface SpeechRecognitionAlternativeLike {
  transcript: string;
}

interface SpeechRecognitionResultLike {
  0: SpeechRecognitionAlternativeLike;
}

interface SpeechRecognitionEventLike {
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionInstance {
  lang: string;
  interimResults: boolean;
  maxAlternatives: number;
  onresult: ((e: SpeechRecognitionEventLike) => void) | null;
  onerror: (() => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
}

export default function VoiceControls({ onTranscript, textToRead }: VoiceControlsProps) {
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [sttSupported, setSttSupported] = useState(false);
  const [ttsSupported, setTtsSupported] = useState(false);
  const recRef = useRef<SpeechRecognitionInstance | null>(null);

  useEffect(() => {
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionInstance;
      webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
    };
    setSttSupported(Boolean(win.SpeechRecognition || win.webkitSpeechRecognition));
    setTtsSupported(typeof window !== "undefined" && "speechSynthesis" in window);

    return () => {
      try {
        recRef.current?.stop();
        window.speechSynthesis?.cancel();
      } catch {
        // ignore
      }
    };
  }, []);

  const toggleListen = () => {
    if (listening) {
      recRef.current?.stop();
      setListening(false);
      return;
    }
    const win = window as unknown as {
      SpeechRecognition?: new () => SpeechRecognitionInstance;
      webkitSpeechRecognition?: new () => SpeechRecognitionInstance;
    };
    const SpeechRec = win.SpeechRecognition || win.webkitSpeechRecognition;
    if (!SpeechRec) return;

    const rec = new SpeechRec();
    rec.lang = "en-IN";
    rec.interimResults = false;
    rec.maxAlternatives = 1;
    rec.onresult = (e) => {
      const transcript = e.results?.[0]?.[0]?.transcript;
      if (transcript) onTranscript(transcript);
    };
    rec.onerror = () => setListening(false);
    rec.onend = () => setListening(false);
    recRef.current = rec;
    setListening(true);
    rec.start();
  };

  const toggleSpeak = () => {
    if (!ttsSupported || !textToRead) return;
    if (speaking) {
      window.speechSynthesis.cancel();
      setSpeaking(false);
      return;
    }
    window.speechSynthesis.cancel();
    const clean = textToRead.replace(/[#*`_\[\]]/g, " ").slice(0, 3500);
    const utter = new SpeechSynthesisUtterance(clean);
    utter.rate = 1.0;
    utter.onend = () => setSpeaking(false);
    utter.onerror = () => setSpeaking(false);
    setSpeaking(true);
    window.speechSynthesis.speak(utter);
  };

  return (
    <div className="inline-flex items-center gap-1.5">
      {sttSupported ? (
        <button
          type="button"
          onClick={toggleListen}
          title={listening ? "Stop voice input" : "Ask by voice"}
          className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
            listening
              ? "bg-red-50 border-red-300 text-red-700 animate-pulse"
              : "bg-white border-slate-200 text-slate-700 hover:bg-emerald-50 hover:border-emerald-300"
          }`}
        >
          {listening ? <MicOff className="w-3.5 h-3.5" /> : <Mic className="w-3.5 h-3.5" />}
          {listening ? "Listening..." : "Voice"}
        </button>
      ) : (
        <span
          className="text-[11px] text-slate-400 px-2"
          title="Speech recognition requires Chrome or Edge"
        >
          Voice input: Chrome/Edge
        </span>
      )}

      {ttsSupported && textToRead && (
        <button
          type="button"
          onClick={toggleSpeak}
          title={speaking ? "Stop reading" : "Listen to AI explanation"}
          className={`inline-flex items-center gap-1 px-2.5 py-1.5 rounded-lg text-xs font-medium border transition-colors ${
            speaking
              ? "bg-emerald-600 border-emerald-600 text-white"
              : "bg-white border-slate-200 text-slate-700 hover:bg-emerald-50 hover:border-emerald-300"
          }`}
        >
          {speaking ? <Square className="w-3 h-3" /> : <Volume2 className="w-3.5 h-3.5" />}
          {speaking ? "Stop" : "Listen"}
        </button>
      )}
    </div>
  );
}
