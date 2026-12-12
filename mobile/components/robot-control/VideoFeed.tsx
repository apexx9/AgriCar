import { Feather } from "@expo/vector-icons"
import { useEffect, useMemo, useRef, useState } from "react"
import { Image, Platform, Text, View } from "react-native"
import { WebView, WebViewMessageEvent } from "react-native-webview"

interface VideoFeedProps {
  /** MJPEG URL from the Pi, e.g. http://192.168.1.50:5000/stream.mjpg */
  url: string | null
  /** called with "live" | "connecting" | "offline" */
  onStatusChange?: (status: VideoStatus) => void
}

export type VideoStatus = "live" | "connecting" | "offline"

/**
 * Live MJPEG video from the Raspberry Pi (detection boxes are drawn on the Pi).
 *
 * React Native's <Image> can't play MJPEG on Android, so on phones the stream
 * is shown by an <img> tag inside a WebView. That is the lowest-latency
 * option available without a native module: the browser engine decodes each
 * JPEG as it arrives, with no buffering. If the stream drops it reconnects.
 */
export function VideoFeed({ url, onStatusChange }: VideoFeedProps) {
  const [status, setStatus] = useState<VideoStatus>("connecting")
  const [webKey, setWebKey] = useState(0)
  const watchdog = useRef<ReturnType<typeof setTimeout> | null>(null)

  useEffect(() => {
    onStatusChange?.(status)
  }, [status, onStatusChange])

  // If no frame has loaded for a while, rebuild the WebView
  useEffect(() => {
    if (!url || Platform.OS === "web") return
    if (watchdog.current) clearTimeout(watchdog.current)
    if (status !== "live") {
      watchdog.current = setTimeout(() => setWebKey((k) => k + 1), 6000)
    }
    return () => {
      if (watchdog.current) clearTimeout(watchdog.current)
    }
  }, [status, url, webKey])

  const html = useMemo(() => (url ? buildHtml(url) : ""), [url])

  if (!url) {
    return <Placeholder text="NO VIDEO SOURCE" />
  }

  if (Platform.OS === "web") {
    // Browsers render MJPEG natively in an <img>
    return (
      <Image
        source={{ uri: url }}
        style={{ width: "100%", height: "100%", backgroundColor: "#000" }}
        resizeMode="contain"
        onLoad={() => setStatus("live")}
        onError={() => setStatus("offline")}
      />
    )
  }

  const onMessage = (e: WebViewMessageEvent) => {
    const msg = e.nativeEvent.data
    if (msg === "live" || msg === "offline" || msg === "connecting") setStatus(msg)
  }

  return (
    <View style={{ flex: 1, backgroundColor: "#000" }}>
      <WebView
        key={webKey}
        source={{ html, baseUrl: "" }}
        originWhitelist={["*"]}
        onMessage={onMessage}
        javaScriptEnabled
        scrollEnabled={false}
        bounces={false}
        overScrollMode="never"
        mixedContentMode="always"
        allowsInlineMediaPlayback
        mediaPlaybackRequiresUserAction={false}
        cacheEnabled={false}
        androidLayerType="hardware"
        style={{ flex: 1, backgroundColor: "#000" }}
        containerStyle={{ backgroundColor: "#000" }}
        onError={() => setStatus("offline")}
        onHttpError={() => setStatus("offline")}
        pointerEvents="none"
      />
      {status !== "live" && (
        <View className="absolute inset-0 items-center justify-center" pointerEvents="none">
          <Placeholder text={status === "offline" ? "VIDEO OFFLINE - RETRYING" : "CONNECTING TO CAMERA"} />
        </View>
      )}
    </View>
  )
}

function Placeholder({ text }: { text: string }) {
  return (
    <View className="flex-1 items-center justify-center bg-black/60 w-full">
      <Feather name="video-off" size={28} color="#94a3b8" />
      <Text className="text-slate-400 font-mono text-xs mt-2">{text}</Text>
    </View>
  )
}

function buildHtml(url: string): string {
  const safe = JSON.stringify(url)
  return `<!doctype html><html><head>
<meta name="viewport" content="width=device-width,initial-scale=1,maximum-scale=1,user-scalable=no">
<style>html,body{margin:0;height:100%;background:#000;overflow:hidden}
img{width:100%;height:100%;object-fit:contain;display:block}</style></head>
<body><img id="v" alt=""><script>
(function(){
  var img=document.getElementById('v'), base=${safe}, live=false, timer=null;
  function post(s){ if(window.ReactNativeWebView) window.ReactNativeWebView.postMessage(s); }
  function start(){
    live=false; post('connecting');
    img.src = base + (base.indexOf('?')<0?'?':'&') + 't=' + Date.now();
  }
  function markLive(){ if(!live && img.naturalWidth>0){ live=true; post('live'); } }
  // Some engines only fire onload when an MJPEG stream ends, so also poll
  img.onload=markLive;
  setInterval(markLive,300);
  img.onerror=function(){ live=false; post('offline'); clearTimeout(timer); timer=setTimeout(start,1000); };
  start();
})();
</script></body></html>`
}
