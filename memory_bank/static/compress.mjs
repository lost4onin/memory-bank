// Shrinks a photo in the browser before upload: scale to the long edge, step the WebP quality
// down, then scale down in 15% steps until it is under the target or reaches the floor.
// The server re-encodes everything again; this only saves the phone's data and time.

export const STEPS = Object.freeze({ floorEdge: 640, qualities: [0.8, 0.7, 0.6, 0.5], scale: 0.85 });

export function fit(width, height, edge) {
  const scale = Math.min(1, edge / Math.max(width, height));
  return [Math.max(1, Math.round(width * scale)), Math.max(1, Math.round(height * scale))];
}

// image: { width, height, encode(width, height, quality) -> Promise<Blob-like with size> }
export async function compress(image, longEdge, targetBytes, steps = STEPS) {
  let edge = Math.min(longEdge, Math.max(image.width, image.height));
  const floor = Math.min(steps.floorEdge, edge);
  let best = null;
  for (;;) {
    const [width, height] = fit(image.width, image.height, edge);
    for (const quality of steps.qualities) {
      const blob = await image.encode(width, height, quality);
      if (best === null || blob.size < best.size) best = blob;
      if (blob.size <= targetBytes) return best;
    }
    if (edge <= floor) return best;
    edge = Math.max(floor, Math.floor(edge * steps.scale));
  }
}

export function formatSize(bytes) {
  if (bytes >= 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${Math.max(1, Math.round(bytes / 1024))} KB`;
}
