import { MaterialCommunityIcons } from "@expo/vector-icons"
import { BlurView } from "expo-blur"
import { Text, View } from "react-native"

import { DetectionCategory, DetectionsPayload } from "@/constants/socket"

export const CATEGORY_STYLE: Record<DetectionCategory, { color: string; icon: string; label: string }> = {
  pest: { color: "#f97316", icon: "bug", label: "PEST" },
  disease: { color: "#ef4444", icon: "leaf-off", label: "DISEASE" },
  healthy: { color: "#22c55e", icon: "leaf", label: "HEALTHY" },
  other: { color: "#22d3ee", icon: "eye", label: "OBJECT" },
}

interface DetectionPanelProps {
  detections: DetectionsPayload | null
  detectorActive: boolean
  latencyMs: number | null
  cameraFps?: number
}

/** Live ML results from the Pi, shown over the video. */
export function DetectionPanel({ detections, detectorActive, latencyMs, cameraFps }: DetectionPanelProps) {
  const stale = !detections || Date.now() - (detections.receivedAt ?? 0) > 2000
  const items = stale ? [] : detections!.items.slice(0, 4)
  const alert = items.find((d) => d.category === "pest" || d.category === "disease")

  return (
    <View className="absolute right-4 top-[124px] z-10 w-[230px]" pointerEvents="none">
      <BlurView
        intensity={30}
        tint="dark"
        className="rounded-xl overflow-hidden p-3"
        style={{ borderWidth: 1, borderColor: alert ? CATEGORY_STYLE[alert.category].color : "rgba(255,255,255,0.1)" }}
      >
        <View className="flex-row items-center justify-between mb-2">
          <Text className="text-white/80 font-mono text-[11px] font-bold">CROP SCAN</Text>
          <Text className="text-white/50 font-mono text-[10px]">
            {latencyMs != null ? `${latencyMs}ms` : "--"}
            {cameraFps ? ` · ${cameraFps.toFixed(0)}fps` : ""}
            {!stale && detections ? ` · AI ${detections.inferenceMs.toFixed(0)}ms` : ""}
          </Text>
        </View>

        {!detectorActive ? (
          <Text className="text-white/50 font-mono text-[11px]">No model loaded on the Pi</Text>
        ) : items.length === 0 ? (
          <Text className="text-white/50 font-mono text-[11px]">Scanning… nothing detected</Text>
        ) : (
          items.map((d, i) => {
            const style = CATEGORY_STYLE[d.category] ?? CATEGORY_STYLE.other
            return (
              <View key={`${d.label}-${i}`} className="flex-row items-center mb-1">
                <MaterialCommunityIcons name={style.icon as any} size={14} color={style.color} />
                <Text className="font-mono text-[10px] ml-1 w-[58px]" style={{ color: style.color }}>
                  {style.label}
                </Text>
                <Text className="text-white font-mono text-[11px] flex-1" numberOfLines={1}>
                  {prettyLabel(d.label)}
                </Text>
                <Text className="text-white/70 font-mono text-[11px] ml-1">{Math.round(d.score * 100)}%</Text>
              </View>
            )
          })
        )}
      </BlurView>
    </View>
  )
}

/** "Tomato___Early_blight" -> "Tomato · Early blight" */
export function prettyLabel(label: string): string {
  return label.replace(/_{3}/g, " · ").replace(/_/g, " ").trim()
}
