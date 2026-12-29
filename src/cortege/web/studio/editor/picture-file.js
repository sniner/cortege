// Prepares a chosen picture for the service, which does not read every format that a browser
// can show, for example SVG, and in Safari HEIC.

const SHORT = 512; // pixels of the shorter side, as large as the service keeps it

/** The picture as PNG, or the file as it is if the browser cannot show it. */
export async function pictureFile(file) {
  try {
    const image = new Image();
    image.src = await address(file);
    await image.decode();
    const { naturalWidth: width, naturalHeight: height } = image;
    const scale = SHORT / Math.min(width, height);
    const canvas = document.createElement("canvas");
    Object.assign(canvas, { width: Math.round(width * scale), height: Math.round(height * scale) });
    canvas.getContext("2d").drawImage(image, 0, 0, canvas.width, canvas.height);
    return await new Promise((done) => canvas.toBlob((png) => done(png ?? file), "image/png"));
  } catch {
    return file;
  }
}

/** The content policy of the page allows data: for pictures, but not blob:. */
function address(file) {
  return new Promise((done, fail) => {
    const reader = new FileReader();
    reader.onload = () => done(reader.result);
    reader.onerror = () => fail(reader.error);
    reader.readAsDataURL(file);
  });
}
