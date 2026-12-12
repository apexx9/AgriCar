import { FontAwesome5 } from "@expo/vector-icons"
import { LinearGradient } from "expo-linear-gradient"
import { Dimensions, Text, View } from "react-native"

import { VideoFeed, VideoStatus } from "./VideoFeed"

const { width, height } = Dimensions.get("window")

interface BackgroundViewProps {
  colors: {
    info: string;
  };
  videoMode: boolean;
  /** Live MJPEG stream from the Raspberry Pi */
  videoUrl?: string | null;
  onVideoStatus?: (status: VideoStatus) => void;
}
export function BackgroundView({ colors, videoMode, videoUrl = null, onVideoStatus }: BackgroundViewProps) {

  return (
    <View className="absolute inset-0">
      <LinearGradient 
        colors={['rgba(15, 23, 42, 1)', 'rgba(21, 31, 50, 1)']} 
        className="flex-1"
      />
      
      {/* Live camera feed from the Pi (ESP32-CAM frames + detection overlay) */}
      {videoMode ? (
        <View className="absolute inset-0">
          <VideoFeed url={videoUrl} onStatusChange={onVideoStatus} />
        </View>
      ) : (
        // Remote control mode (no video) - show a stylized grid/map view
        <View className="absolute inset-0 flex items-center justify-center">
          <View className="h-3/4 w-3/4 border border-cyan-500/20 rounded-lg overflow-hidden">
            {/* Grid pattern for map */}
            <View className="absolute inset-0">
              {Array.from({ length: 30 }).map((_, i) => (
                <View key={`h-map-${i}`} className="w-full h-px bg-cyan-500/10" style={{ top: i * 20 }} />
              ))}
              {Array.from({ length: 30 }).map((_, i) => (
                <View key={`v-map-${i}`} className="h-full w-px bg-cyan-500/10" style={{ left: i * 20 }} />
              ))}
            </View>
            
            {/* Map indicators */}
            <View className="absolute top-5 left-5 bg-slate-900/80 px-3 py-2 rounded border border-white/10">
              <Text className="text-white/70 font-mono text-xs">MAP VIEW</Text>
              <Text className="text-cyan-400 font-mono text-xs">SECTOR 4-A</Text>
            </View>
            
            {/* Robot position on map */}
            <View className="absolute" style={{ top: '50%', left: '50%', marginLeft: -10, marginTop: -10 }}>
              <View className="h-5 w-5 rounded-full bg-green-400" />
              <View className="absolute h-12 w-12 rounded-full border border-green-400/50 top-[-14px] left-[-14px]" />
              <View className="absolute h-20 w-20 rounded-full border border-green-400/30 top-[-30px] left-[-30px]" />
            </View>
            
            {/* Path indicators */}
            <View className="absolute inset-0">
              <View className="w-1/2 h-0.5 bg-green-400/30 absolute top-1/2 left-0" />
              <View className="w-0.5 h-1/3 bg-green-400/30 absolute top-1/3 left-1/2" />
            </View>
          </View>
        </View>
      )}
      
      {/* Grid overlay with position markers - map mode only, so the video stays clear */}
      {!videoMode && (
      <View className="absolute inset-0" pointerEvents="none">
        <View className="opacity-15">
          {Array.from({ length: 20 }).map((_, i) => (
            <View key={`h-${i}`} className="w-full h-px bg-white" style={{ top: i * 40 }} />
          ))}
          {Array.from({ length: 10 }).map((_, i) => (
            <View key={`v-${i}`} className="h-full w-px bg-white" style={{ left: i * 40 }} />
          ))}
        </View>
        
        {/* Directional compass */}
        <View className="absolute top-4 right-4 bg-black/30 rounded-full p-2">
          <FontAwesome5 name="compass" size={24} color={colors.info} />
        </View>
        
        {/* Robot position indicator (simulated) */}
        <View className="absolute" style={{ top: height * 0.4, left: width * 0.5 }}>
          <View className="h-4 w-4 rounded-full bg-cyan-400" />
          <View className="absolute h-12 w-12 rounded-full border border-cyan-400/50 top-[-4] left-[-4]" />
          <View className="absolute h-20 w-20 rounded-full border border-cyan-400/20 top-[-8] left-[-8]" />
        </View>
      </View>
      )}
    </View>
  );
}