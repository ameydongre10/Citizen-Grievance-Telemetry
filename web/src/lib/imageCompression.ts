export const MAX_PHOTO_BYTES = 8 * 1024 * 1024;
const COMPRESS_TRIGGER_BYTES = 1_200_000;
const MAX_DIMENSION_PX = 1600;
const ALLOWED_MIME_TYPES = new Set([
  "image/jpeg",
  "image/png",
  "image/webp",
]);

export interface ProcessedPhoto {
  file: File;
  dataUrl: string;
  compressed: boolean;
  originalBytes: number;
  finalBytes: number;
}

function readAsDataUrl(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result));
    reader.onerror = () => reject(new Error("READ_FAILED"));
    reader.readAsDataURL(blob);
  });
}

function loadImage(objectUrl: string): Promise<HTMLImageElement> {
  return new Promise((resolve, reject) => {
    const img = new Image();
    img.onload = () => resolve(img);
    img.onerror = () => reject(new Error("DECODE_FAILED"));
    img.src = objectUrl;
  });
}

function canvasToBlob(
  canvas: HTMLCanvasElement,
  quality: number
): Promise<Blob> {
  return new Promise((resolve, reject) => {
    canvas.toBlob(
      (blob) => {
        if (!blob) {
          reject(new Error("ENCODE_FAILED"));
          return;
        }
        resolve(blob);
      },
      "image/jpeg",
      quality
    );
  });
}

export async function processSelectedPhoto(
  inputFile: File
): Promise<ProcessedPhoto> {
  if (inputFile.type && !ALLOWED_MIME_TYPES.has(inputFile.type.toLowerCase())) {
    throw new Error("UNSUPPORTED_FORMAT");
  }

  const objectUrl = URL.createObjectURL(inputFile);
  try {
    const img = await loadImage(objectUrl);
    const needsResize =
      img.naturalWidth > MAX_DIMENSION_PX ||
      img.naturalHeight > MAX_DIMENSION_PX;
    const needsCompression =
      inputFile.size > COMPRESS_TRIGGER_BYTES || needsResize;

    if (!needsCompression) {
      const dataUrl = await readAsDataUrl(inputFile);
      return {
        file: inputFile,
        dataUrl,
        compressed: false,
        originalBytes: inputFile.size,
        finalBytes: inputFile.size,
      };
    }

    const scale = Math.min(
      1,
      MAX_DIMENSION_PX / Math.max(img.naturalWidth, img.naturalHeight)
    );
    const targetW = Math.max(1, Math.round(img.naturalWidth * scale));
    const targetH = Math.max(1, Math.round(img.naturalHeight * scale));

    const canvas = document.createElement("canvas");
    canvas.width = targetW;
    canvas.height = targetH;
    const ctx = canvas.getContext("2d");
    if (!ctx) {
      throw new Error("CANVAS_UNAVAILABLE");
    }
    ctx.drawImage(img, 0, 0, targetW, targetH);

    let outBlob = await canvasToBlob(canvas, 0.82);
    if (outBlob.size > MAX_PHOTO_BYTES) {
      outBlob = await canvasToBlob(canvas, 0.65);
    }
    if (outBlob.size > MAX_PHOTO_BYTES) {
      throw new Error("TOO_LARGE");
    }

    const outFile = new File([outBlob], "grievance-photo.jpg", {
      type: "image/jpeg",
    });
    const dataUrl = await readAsDataUrl(outBlob);

    return {
      file: outFile,
      dataUrl,
      compressed: true,
      originalBytes: inputFile.size,
      finalBytes: outFile.size,
    };
  } catch (err) {
    if (err instanceof Error && err.message === "DECODE_FAILED") {
      throw new Error("UNSUPPORTED_FORMAT");
    }
    throw err;
  } finally {
    URL.revokeObjectURL(objectUrl);
  }
}

export function dataUrlToFile(dataUrl: string, fileName: string): File {
  const [header, base64] = dataUrl.split(",");
  const mimeMatch = /data:([^;]+);/.exec(header ?? "");
  const mime = mimeMatch ? mimeMatch[1] : "image/jpeg";
  const binary = atob(base64 ?? "");
  const bytes = new Uint8Array(binary.length);
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i);
  }
  return new File([bytes], fileName, { type: mime });
}
