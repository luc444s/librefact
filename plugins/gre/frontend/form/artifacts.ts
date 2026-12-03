import type { ArtifactRead } from "../types";

/** Decode the backend `content_base64` into raw bytes, in the browser. */
export function decodeArtifactBase64(artifact: ArtifactRead): Uint8Array {
  const binary = atob(artifact.content_base64);
  const bytes = new Uint8Array(binary.length);
  for (let index = 0; index < binary.length; index += 1) {
    bytes[index] = binary.charCodeAt(index);
  }
  return bytes;
}

/**
 * Trigger a browser download for an artifact already fetched from the API.
 * Keeps the server filename, which is series/correlative based.
 */
export function saveArtifact(artifact: ArtifactRead): void {
  if (typeof document === "undefined" || typeof URL === "undefined") {
    return;
  }
  const bytes = decodeArtifactBase64(artifact);
  const buffer = new ArrayBuffer(bytes.byteLength);
  new Uint8Array(buffer).set(bytes);
  const blob = new Blob([buffer], { type: artifact.mime_type || "application/octet-stream" });
  const url = URL.createObjectURL(blob);
  try {
    const link = document.createElement("a");
    link.href = url;
    link.download = artifact.filename;
    link.rel = "noopener";
    document.body.appendChild(link);
    link.click();
    link.remove();
  } finally {
    URL.revokeObjectURL(url);
  }
}
