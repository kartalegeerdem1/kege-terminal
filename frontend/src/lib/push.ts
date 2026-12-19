import { api } from "./api";

function b64ToUint8(b64: string) {
  const pad = "=".repeat((4 - (b64.length % 4)) % 4);
  const raw = atob((b64 + pad).replace(/-/g, "+").replace(/_/g, "/"));
  return Uint8Array.from([...raw].map((c) => c.charCodeAt(0)));
}

export async function registerSW() {
  if ("serviceWorker" in navigator) {
    try { return await navigator.serviceWorker.register("/sw.js"); } catch { return null; }
  }
  return null;
}

export function pushSupport(): string | null {
  if (!("serviceWorker" in navigator)) return "Bu tarayıcı service worker desteklemiyor.";
  if (!("PushManager" in window)) {
    const ios = /iPad|iPhone|iPod/.test(navigator.userAgent) || (navigator.platform === "MacIntel" && navigator.maxTouchPoints > 1);
    return ios ? "iPhone/iPad'de Web Push yalnızca Ana Ekran'a eklenmiş uygulamada (iOS 16.4+) çalışır." : "Bu tarayıcı Web Push desteklemiyor.";
  }
  if (!window.isSecureContext) return "Web Push yalnızca HTTPS (veya localhost) üzerinde çalışır.";
  return null;
}

/** Yalnızca kullanıcının bilinçli tıklamasıyla çağrılır. */
export async function enablePush(publicKey: string): Promise<string> {
  const err = pushSupport();
  if (err) throw new Error(err);
  const perm = await Notification.requestPermission();
  if (perm !== "granted") throw new Error("Bildirim izni verilmedi.");
  const reg = (await navigator.serviceWorker.getRegistration()) ?? (await registerSW());
  if (!reg) throw new Error("Service worker kaydedilemedi.");
  await navigator.serviceWorker.ready;
  const sub = await reg.pushManager.subscribe({ userVisibleOnly: true, applicationServerKey: b64ToUint8(publicKey) });
  const j = sub.toJSON();
  await api("/push/subscribe", { method: "POST", body: { endpoint: j.endpoint, keys: j.keys } });
  return "Web Push bu cihazda etkinleştirildi.";
}

export async function disablePush(): Promise<void> {
  const reg = await navigator.serviceWorker?.getRegistration();
  const sub = await reg?.pushManager.getSubscription();
  if (sub) {
    const j = sub.toJSON();
    await api("/push/unsubscribe", { method: "POST", body: { endpoint: j.endpoint, keys: j.keys ?? {} } });
    await sub.unsubscribe();
  }
}
