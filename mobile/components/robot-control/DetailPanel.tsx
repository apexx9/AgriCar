import { Feather, MaterialCommunityIcons } from "@expo/vector-icons"
import { BlurView } from "expo-blur"
import { ScrollView, Text, TouchableOpacity, View } from "react-native"
import Animated from "react-native-reanimated"

import { RobotTelemetry } from "@/constants/socket"
import type { DetectionEvent } from "@/context/ConnectionContext"
import { CATEGORY_STYLE, prettyLabel } from "./DetectionPanel"

interface DetailPanelProps {
  style: {
    transform: { translateX: number }[]
    opacity: number
  }
  isVisible: boolean
  toggleDetailPanel: () => void
  batteryLevel: number
  connectionType: string
  telemetry?: RobotTelemetry | null
  serverAddress?: string
  latencyMs?: number | null
  detectionHistory?: DetectionEvent[]
}

const fmt = (v: number | null | undefined, suffix = "", digits = 0) =>
  v === null || v === undefined ? "--" : `${v.toFixed(digits)}${suffix}`

const fmtUptime = (s?: number) => {
  if (!s && s !== 0) return "--"
  const h = Math.floor(s / 3600)
  const m = Math.floor((s % 3600) / 60)
  return h ? `${h}h ${m}m` : `${m}m`
}

function Row({ label, value, color }: { label: string; value: string; color?: string }) {
  return (
    <View className="flex-row justify-between">
      <Text className="text-white/70 font-mono text-xs">{label}</Text>
      <Text className="font-mono text-xs" style={{ color: color ?? "#ffffff" }}>{value}</Text>
    </View>
  )
}

export function DetailPanel({
  style,
  toggleDetailPanel,
  batteryLevel,
  connectionType,
  telemetry,
  serverAddress,
  latencyMs,
  detectionHistory = [],
}: DetailPanelProps) {
  const host = serverAddress ? serverAddress.replace(/^wss?:\/\//, "").split("/")[0] : "--"

  return (
    <Animated.View style={style} className="absolute top-16 bottom-20 right-0 w-[300px] z-20">
      <BlurView intensity={40} tint="dark" className="flex-1 rounded-l-2xl p-4 border-l border-t border-b border-white/10">
        <View className="flex-row justify-between items-center mb-4">
          <Text className="text-white font-bold font-mono">SYSTEM DETAILS</Text>
          <TouchableOpacity onPress={toggleDetailPanel}>
            <Feather name="x" size={20} color="#ffffff" />
          </TouchableOpacity>
        </View>

        <ScrollView showsVerticalScrollIndicator={false}>
          <View className="space-y-5">
            <View>
              <Text className="text-white/60 font-mono text-xs mb-1">RASPBERRY PI</Text>
              <View className="bg-black/20 rounded-lg p-3 space-y-2">
                <Row label="Battery" value={batteryLevel >= 0 ? `${Math.round(batteryLevel)}%` : "--"} />
                <Row label="CPU Temp" value={fmt(telemetry?.cpuTemp, "°C", 1)}
                  color={(telemetry?.cpuTemp ?? 0) > 75 ? "#f59e0b" : undefined} />
                <Row label="CPU Load" value={fmt(telemetry?.cpuLoad, "%")} />
                <Row label="Uptime" value={fmtUptime(telemetry?.uptime)} />
                <Row label="Mode" value={telemetry?.mode ?? "--"} />
                <Row label="Motors L / R"
                  value={telemetry ? `${telemetry.motors.left.toFixed(2)} / ${telemetry.motors.right.toFixed(2)}` : "--"}
                  color={telemetry?.motors.estop ? "#ef4444" : undefined} />
              </View>
            </View>

            <View>
              <Text className="text-white/60 font-mono text-xs mb-1">VIDEO & AI</Text>
              <View className="bg-black/20 rounded-lg p-3 space-y-2">
                <Row label="ESP32-CAM" value={telemetry ? (telemetry.camera.connected ? "online" : "offline") : "--"}
                  color={telemetry && !telemetry.camera.connected ? "#ef4444" : "#2dd36f"} />
                <Row label="Camera FPS" value={fmt(telemetry?.camera.fps, "", 1)} />
                <Row label="Model" value={telemetry ? (telemetry.detector.active ? (telemetry.detector.enabled ? "running" : "paused") : "none") : "--"} />
                <Row label="Inference" value={fmt(telemetry?.detector.inferenceMs, " ms")} />
                <Row label="AI FPS" value={fmt(telemetry?.detector.fps, "", 1)} />
                <Row label="Recording" value={telemetry?.recording ? "ON" : "off"}
                  color={telemetry?.recording ? "#ef4444" : undefined} />
              </View>
            </View>

            <View>
              <Text className="text-white/60 font-mono text-xs mb-1">CONNECTION</Text>
              <View className="bg-black/20 rounded-lg p-3 space-y-2">
                <Row label="Robot" value={host} />
                <Row label="Protocol" value={connectionType.toUpperCase()} />
                <Row label="Round trip" value={fmt(latencyMs, " ms")}
                  color={(latencyMs ?? 0) > 150 ? "#f59e0b" : undefined} />
              </View>
            </View>

            <View>
              <Text className="text-white/60 font-mono text-xs mb-1">FINDINGS THIS SESSION ({detectionHistory.length})</Text>
              <View className="bg-black/20 rounded-lg p-3 space-y-2">
                {detectionHistory.length === 0 ? (
                  <Text className="text-white/50 font-mono text-xs">No pests or disease found yet</Text>
                ) : (
                  detectionHistory.map((d, i) => {
                    const s = CATEGORY_STYLE[d.category] ?? CATEGORY_STYLE.other
                    const time = new Date(d.timestamp * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false })
                    return (
                      <View key={`${d.label}-${d.timestamp}-${i}`} className="flex-row items-center">
                        <MaterialCommunityIcons name={s.icon as any} size={13} color={s.color} />
                        <Text className="text-white font-mono text-[11px] flex-1 ml-1" numberOfLines={1}>
                          {prettyLabel(d.label)}
                        </Text>
                        <Text className="text-white/60 font-mono text-[10px] ml-1">
                          {Math.round(d.score * 100)}% · {time}
                        </Text>
                      </View>
                    )
                  })
                )}
              </View>
            </View>
          </View>
        </ScrollView>
      </BlurView>
    </Animated.View>
  )
}