// frontend/src/components/TranscriptDisplay.tsx
import { motion, AnimatePresence } from "framer-motion";

interface Props {
  transcription: string;
  speech: string;
  actionMessage: string;
}

export function TranscriptDisplay({
  transcription, speech, actionMessage
}: Props) {
  return (
    <div className="w-full max-w-md space-y-3 px-8 my-4">

      <AnimatePresence mode="wait">
        {transcription && (
          <motion.div
            key={transcription}
            className="rounded-2xl px-4 py-3"
            style={{ background: "rgba(255,255,255,0.05)" }}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
          >
            <p className="text-xs text-gray-500 mb-1">Tú dijiste</p>
            <p className="text-white text-sm">"{transcription}"</p>
          </motion.div>
        )}
      </AnimatePresence>

      <AnimatePresence mode="wait">
        {speech && (
          <motion.div
            key={speech}
            className="rounded-2xl px-4 py-3"
            style={{ background: "rgba(255,110,180,0.08)", border: "1px solid rgba(255,110,180,0.2)" }}
            initial={{ opacity: 0, y: 10 }}
            animate={{ opacity: 1, y: 0 }}
            exit={{ opacity: 0 }}
          >
            <p className="text-xs mb-1" style={{ color: "#ff6eb4" }}>
              Sakura-chan 🌸
            </p>
            <p className="text-white text-sm">{speech}</p>
          </motion.div>
        )}
      </AnimatePresence>

      <AnimatePresence>
        {actionMessage && (
          <motion.div
            key={actionMessage}
            className="rounded-xl px-3 py-2 text-center"
            style={{ background: "rgba(52,211,153,0.08)" }}
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            exit={{ opacity: 0 }}
          >
            <p className="text-xs" style={{ color: "#34d399" }}>
              {actionMessage}
            </p>
          </motion.div>
        )}
      </AnimatePresence>
    </div>
  );
}