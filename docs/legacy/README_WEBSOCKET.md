> **Note:** the app now talks to the Raspberry Pi server (`raspberry-pi/`) at `ws://<pi-ip>:5000/ws`.
> The current protocol is in [docs/ARCHITECTURE.md](../ARCHITECTURE.md); this file describes the older server.

# WebSocket Integration with Python Robot Server

This document explains how to connect the React Native robot control app to the Python WebSocket server.

## Python Server Protocol

The Python server expects WebSocket messages in the following formats:

### 1. Joystick Movement
```json
{
  "type": "joystick",
  "left": 0.5,
  "right": -0.3
}
```

### 2. Emergency Stop
```json
{
  "type": "stop"
}
```

### 3. Recording Control
```json
{
  "type": "record",
  "action": "start"
}
```
or
```json
{
  "type": "record",
  "action": "stop"
}
```

### 4. Mode Switching
```json
{
  "type": "mode",
  "mode": "AUTONOMOUS"
}
```
or
```json
{
  "type": "mode",
  "mode": "MANUAL"
}
```

## Setup Instructions

1. **Start the Python Server**: Run your Python server script on the robot/computer
2. **Get the Server IP**: The Python server will log its IP address when it starts
3. **Update App Configuration**: In the app, enter the server IP address when connecting

## Default Connection Settings

- Default WebSocket URL: `ws://172.20.10.3:5000`
- You can change this in `/constants/socket.ts`
- Or enter a different IP when connecting through the app

## Message Flow

1. **Connection**: App connects to `ws://[server-ip]:5000`
2. **Welcome**: Server sends welcome message
3. **Status**: Server confirms connection
4. **Commands**: App sends joystick/control commands
5. **Responses**: Server logs received commands and controls robot

## Troubleshooting

1. **Connection Failed**: 
   - Verify Python server is running
   - Check IP address is correct
   - Ensure port 5000 is not blocked

2. **Commands Not Working**:
   - Check console logs for WebSocket errors
   - Verify message format matches Python server expectations

3. **Network Issues**:
   - Ensure devices are on same network
   - Check firewall settings
   - Try connecting from desktop browser first: `ws://[ip]:5000`

## Testing the Connection

You can test the WebSocket connection manually using a browser console:

```javascript
const ws = new WebSocket('ws://[your-server-ip]:5000');
ws.onopen = () => console.log('Connected');
ws.onmessage = (e) => console.log('Received:', e.data);

// Send test commands
ws.send(JSON.stringify({type: 'joystick', left: 0.5, right: 0.5}));
ws.send(JSON.stringify({type: 'stop'}));
```
