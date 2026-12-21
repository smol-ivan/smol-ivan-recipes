/**
 * Screenshots are reduced in the browser before the upload. The deployed API runs on Lambda,
 * whose request payload limit is 6 MB, and API Gateway sends a multipart body base64-encoded
 * (about 4/3 of its size), so the images must stay well under that.
 */

/** Longest side, as INGEST_IMAGE_MAX_SIDE on the server (the size Claude works best with), so
 * the server does not reduce them again. */
export const MAX_SIDE_PX = 1568;
const JPEG_QUALITY = 0.85;

/** Total of the reduced images: about 4 MB once base64-encoded, well under Lambda's 6 MB. */
export const MAX_TOTAL_BYTES = 3 * 1024 * 1024;

/** Files larger than this are not even decoded. */
export const MAX_INPUT_BYTES = 25 * 1024 * 1024;

/**
 * The image as a JPEG of at most MAX_SIDE_PX on its longest side, on a white background (a PNG
 * may be transparent). A JPEG that is already small enough and lighter than the result is kept
 * as it is.
 */
export async function shrinkImage(file: File): Promise<File> {
  // createImageBitmap applies the EXIF orientation of photos.
  const bitmap = await createImageBitmap(file);
  try {
    const scale = Math.min(1, MAX_SIDE_PX / Math.max(bitmap.width, bitmap.height));
    const width = Math.max(1, Math.round(bitmap.width * scale));
    const height = Math.max(1, Math.round(bitmap.height * scale));

    const canvas = document.createElement('canvas');
    canvas.width = width;
    canvas.height = height;
    const context = canvas.getContext('2d');
    if (!context) throw new Error('El navegador no pudo procesar la imagen.');
    context.fillStyle = '#ffffff';
    context.fillRect(0, 0, width, height);
    context.drawImage(bitmap, 0, 0, width, height);

    const blob = await new Promise<Blob | null>((resolve) =>
      canvas.toBlob(resolve, 'image/jpeg', JPEG_QUALITY),
    );
    if (!blob) throw new Error('El navegador no pudo procesar la imagen.');
    if (scale === 1 && file.type === 'image/jpeg' && file.size <= blob.size) return file;

    const name = `${file.name.replace(/\.[^.]+$/, '') || 'captura'}.jpg`;
    return new File([blob], name, { type: 'image/jpeg', lastModified: file.lastModified });
  } finally {
    bitmap.close();
  }
}

/** "1.4 MB" or "820 KB". */
export function formatBytes(bytes: number): string {
  if (bytes >= 1024 * 1024) {
    return `${(bytes / 1024 / 1024).toLocaleString('es-MX', { maximumFractionDigits: 1 })} MB`;
  }
  return `${Math.max(1, Math.round(bytes / 1024)).toLocaleString('es-MX')} KB`;
}
