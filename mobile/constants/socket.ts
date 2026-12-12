// Socket configuration constants
export const SOCKET_URL = process.env.EXPO_PUBLIC_SOCKET_URL || 'ws://172.20.10.3:5000/ws';
export const RECONNECT_INTERVAL = 5000 as const;

// WebSocket message types that match the Python server
export type WebSocketMessageType = 
  | 'drive'       // Arcade drive: speed/turn (Raspberry Pi server)
  | 'tank'        // Tank drive motor control commands
  | 'joystick'    // Legacy motor control commands (deprecated)
  | 'stop'        // Emergency stop
  | 'record'      // Recording commands
  | 'mode'        // Mode switching
  | 'status'      // Status updates
  | 'welcome'     // Server welcome message
  | 'telemetry'   // Telemetry data from the Pi (1 Hz)
  | 'detections'  // Pest / disease detections from the Pi
  | 'detector'    // Enable / disable the ML model
  | 'ping'        // Latency probe
  | 'pong'        // Latency probe reply
  | 'error';      // Error messages

// Tank drive command data for tank type
export interface TankData {
  left: number;   // Motor speed for left side (-1 to 1)
  right: number;  // Motor speed for right side (-1 to 1)
}

// Recording command data
export interface RecordData {
  action: 'start' | 'stop';
}

// Mode types that match Python server
export type ModeType = 'AUTONOMOUS' | 'MANUAL';

// WebSocket message interfaces
export interface WebSocketMessage {
  type: WebSocketMessageType;
  [key: string]: any; // Allow additional properties
}

export interface TankMessage extends WebSocketMessage {
  type: 'tank';
  left: number;
  right: number;
}

export interface JoystickMessage extends WebSocketMessage {
  type: 'joystick';
  left: number;
  right: number;
}

export interface StopMessage extends WebSocketMessage {
  type: 'stop';
}

export interface RecordMessage extends WebSocketMessage {
  type: 'record';
  action: 'start' | 'stop';
}

export interface ModeMessage extends WebSocketMessage {
  type: 'mode';
  mode: ModeType;
}

export interface StatusMessage extends WebSocketMessage {
  type: 'status';
  data: string;
}

export interface WelcomeMessage extends WebSocketMessage {
  type: 'welcome';
  message: string;
}

export type TypedWebSocketMessage = 
  | { type: 'tank'; left: number; right: number }
  | { type: 'joystick'; left: number; right: number }
  | { type: 'stop' }
  | { type: 'record'; action: 'start' | 'stop' }
  | { type: 'mode'; mode: 'AUTONOMOUS' | 'MANUAL' }
  | { type: 'drive'; speed: number; turn: number; hold: boolean }
  | { type: 'detector'; enabled: boolean }
  | { type: 'ping'; t: number }
  | { speed: number; turn: number; hold: boolean }; // continuous movement (Pi and legacy ESP32)

// ---- Data pushed by the Raspberry Pi server -------------------------------

export type DetectionCategory = 'pest' | 'disease' | 'healthy' | 'other';

export interface Detection {
  label: string;
  score: number;              // 0..1
  category: DetectionCategory;
  box?: [number, number, number, number] | null; // x1,y1,x2,y2 normalised (detectors only)
}

export interface DetectionsPayload {
  frameId: number;
  timestamp: number;          // unix seconds
  inferenceMs: number;
  items: Detection[];
  receivedAt?: number;        // ms, phone clock (set by the app on arrival)
}

export interface RobotTelemetry {
  battery: number | null;
  cpuTemp: number | null;
  cpuLoad: number | null;
  uptime: number;             // seconds
  mode: ModeType;
  recording: boolean;
  camera: { connected: boolean; fps: number };
  detector: { active: boolean; enabled: boolean; fps: number; inferenceMs: number | null };
  motors: { left: number; right: number; driver: string; estop: boolean };
  clients: number;
}

export interface RobotInfo {
  name: string;
  features: { camera: boolean; recording: boolean; autonomous: boolean; telemetry: boolean; detection: boolean };
  video: { path: string; port: number };
  mode: ModeType;
}

export type ServerMessage = 
  | { type: 'welcome'; message: string; robot?: RobotInfo }
  | { type: 'status'; data: string }
  | { type: 'telemetry'; data: RobotTelemetry }
  | { type: 'detections'; data: DetectionsPayload }
  | { type: 'pong'; t: number }
  | { type: 'error'; message: string };