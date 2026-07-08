// frontend/src/components/OrbVisualizer.tsx
import {motion, AnimatePresence} from "framer-motion";
import {RecorderState} from "../hooks/useVoiceRecorder.ts";

interface Props {
    state: RecorderState;
}


const STATE_COLORS: Record<RecorderState, string[]> = {
    idle: ["#ff6eb4", "#ff3d9a", "#c026d3"],
    recording: ["#ff4444", "#ff0000", "#cc0000"],
    listening:  ["#ff4444", "#ff0000", "#cc0000"],
    processing: ["#fbbf24", "#f59e0b", "#d97706"],
    speaking: ["#34d399", "#10b981", "#059669"],
    error: ["#f87171", "#ef4444", "#dc2626"],
};

const STATE_LABELS: Record<string, string> = {
    idle: "Presiona para hablar",
    recording: "Escuchando~nya...",
    listening: "Escuchando~nya...",
    processing: "Pensando~desu...",
    speaking: "Hablando...",
    error: "Error~",
};

export function OrbVisualizer({state}: Props) {
    const colors = STATE_COLORS[state] ?? STATE_COLORS["idle"];

    return (
        <div className="flex flex-col items-center gap-8">

            {/* Outer glow rings */}
            <div className="relative flex items-center justify-center">

                {/* Ring 3 — outermost */}
                <motion.div
                    className="absolute rounded-full"
                    style={{
                        width: 260,
                        height: 260,
                        background: `radial-gradient(circle, ${colors[0]}08, transparent 70%)`,
                    }}
                    animate={{
                        scale: state === "recording" ? [1, 1.3, 1] :
                            state === "speaking" ? [1, 1.2, 1] : [1, 1.05, 1],
                        opacity: state === "idle" ? 0.3 : 0.6,
                    }}
                    transition={{duration: 2, repeat: Infinity, ease: "easeInOut"}}
                />

                {/* Ring 2 */}
                <motion.div
                    className="absolute rounded-full"
                    style={{
                        width: 200,
                        height: 200,
                        background: `radial-gradient(circle, ${colors[1]}15, transparent 70%)`,
                    }}
                    animate={{
                        scale: state === "recording" ? [1, 1.2, 1] :
                            state === "speaking" ? [1.1, 0.95, 1.1] : [1, 1.08, 1],
                    }}
                    transition={{
                        duration: state === "recording" ? 0.8 : 2.5,
                        repeat: Infinity,
                        ease: "easeInOut",
                        delay: 0.2,
                    }}
                />

                {/* Core orb */}
                <motion.div
                    className="relative rounded-full cursor-pointer"
                    style={{
                        width: 140,
                        height: 140,
                        borderRadius: "50%",    // ← add this explicitly
                        background: `radial-gradient(circle at 35% 35%, ${colors[0]}, ${colors[1]}, ${colors[2]})`,
                        boxShadow: `0 0 40px ${colors[0]}80, 0 0 80px ${colors[1]}40`,
                    }}
                    animate={{
                        scale: state === "recording" ? [1, 1.08, 1] :
                            state === "processing" ? [1, 0.95, 1] :
                                state === "speaking" ? [1, 1.05, 0.97, 1] : [1, 1.03, 1],
                        boxShadow: [
                            `0 0 40px ${colors[0]}80, 0 0 80px ${colors[1]}40`,
                            `0 0 60px ${colors[0]}aa, 0 0 120px ${colors[1]}60`,
                            `0 0 40px ${colors[0]}80, 0 0 80px ${colors[1]}40`,
                        ],
                    }}
                    transition={{
                        duration: state === "recording" ? 0.6 :
                            state === "speaking" ? 0.4 : 3,
                        repeat: Infinity,
                        ease: "easeInOut",
                    }}
                    whileHover={{scale: 1.05}}
                    whileTap={{scale: 0.95}}
                >
                    {/* Inner shimmer */}
                    <motion.div
                        className="absolute inset-0 rounded-full"
                        style={{
                            background:
                                "radial-gradient(circle at 30% 25%, rgba(255,255,255,0.35), transparent 60%)",
                        }}
                        animate={{opacity: [0.6, 1, 0.6]}}
                        transition={{duration: 2, repeat: Infinity}}
                    />

                    {/* Processing spinner */}
                    <AnimatePresence>
                        {state === "processing" && (
                            <motion.div
                                className="absolute inset-0 rounded-full border-2 border-transparent"
                                style={{borderTopColor: "rgba(255,255,255,0.8)"}}
                                initial={{opacity: 0}}
                                animate={{opacity: 1, rotate: 360}}
                                exit={{opacity: 0}}
                                transition={{rotate: {duration: 1, repeat: Infinity, ease: "linear"}}}
                            />
                        )}
                    </AnimatePresence>
                </motion.div>
            </div>

            {/* State label */}
            <AnimatePresence mode="wait">
                <motion.p
                    key={state}
                    className="text-sm tracking-widest uppercase"
                    style={{color: colors[0]}}
                    initial={{opacity: 0, y: 8}}
                    animate={{opacity: 1, y: 0}}
                    exit={{opacity: 0, y: -8}}
                    transition={{duration: 0.25}}
                >
                    {STATE_LABELS[state]}
                </motion.p>
            </AnimatePresence>
        </div>
    );
}