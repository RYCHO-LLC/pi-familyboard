import { useEffect, useRef, useState } from "react";

// Screen 3 (steps 6.6, 6.7): one Wyze camera, live. The video comes from docker-wyze-bridge on this Pi over WebRTC
// (the browser's own player, no library); the backend passes our offer to the bridge. Streams only while
// Screen 3 is showing; a dropped or failed stream retries every 10 seconds. `delay` staggers the four starts
// so the bridge isn't asked to dial every camera in the same instant.

const RETRY_MS = 10 * 1000;
const GATHER_MS = 300; // the bridge finds our address from our first packet, so the offer needn't wait for every candidate

export default function Camera({ cam, active, delay = 0 }) {
  const video = useRef(null);
  const [state, setState] = useState("connecting"); // connecting | live | offline

  useEffect(() => {
    if (!active || !cam) return;
    let pc, retry, stopped = false;
    const again = () => {
      if (stopped) return;
      setState("offline");
      pc?.close();
      clearTimeout(retry);
      retry = setTimeout(() => start().catch(again), RETRY_MS);
    };
    const start = async () => {
      pc = new RTCPeerConnection();
      pc.addTransceiver("video", { direction: "recvonly" });
      pc.ontrack = (e) => (video.current.srcObject = e.streams[0] ?? new MediaStream([e.track]));
      pc.onconnectionstatechange = () => {
        if (pc.connectionState === "connected") setState("live");
        else if (pc.connectionState === "failed" || pc.connectionState === "disconnected") again();
      };
      await pc.setLocalDescription(await pc.createOffer());
      await new Promise((done) => {
        pc.onicegatheringstatechange = () => pc.iceGatheringState === "complete" && done();
        setTimeout(done, GATHER_MS);
      });
      const r = await fetch(`/api/cameras/${cam.id}/webrtc`, { method: "POST", body: pc.localDescription.sdp });
      if (!r.ok) throw new Error(`bridge ${r.status}`);
      await pc.setRemoteDescription({ type: "answer", sdp: await r.text() });
    };
    setState("connecting");
    retry = setTimeout(() => start().catch(again), delay);
    return () => {
      stopped = true;
      clearTimeout(retry);
      pc?.close();
    };
  }, [active, cam?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className={`card camera ${state}`}>
      <video ref={video} autoPlay muted playsInline />
      {state !== "live" && <span className="camstate">{state === "connecting" ? "Connecting…" : "Camera offline · retrying"}</span>}
      <span className="camname">
        {state === "live" && <i />}
        {cam.name}
      </span>
    </div>
  );
}
