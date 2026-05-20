/**
 * Camera module — handles getUserMedia stream, capture, and image preview.
 */
const Camera = (() => {
  let stream = null;

  const video = document.getElementById('video-preview');
  const canvas = document.getElementById('capture-canvas');
  const imgPreview = document.getElementById('img-preview');
  const cameraIdle = document.getElementById('camera-idle');
  const viewfinder = document.getElementById('viewfinder');
  const controlsIdle = document.getElementById('controls-idle');
  const controlsLive = document.getElementById('controls-live');
  const controlsCaptured = document.getElementById('controls-captured');

  async function start() {
    try {
      stream = await navigator.mediaDevices.getUserMedia({
        video: {
          facingMode: { ideal: 'environment' },
          width: { ideal: 1920 },
          height: { ideal: 1080 },
        },
        audio: false,
      });
      video.srcObject = stream;
      video.classList.remove('hidden');
      imgPreview.classList.add('hidden');
      cameraIdle.classList.add('hidden');
      viewfinder.classList.remove('hidden');
      controlsIdle.classList.add('hidden');
      controlsLive.classList.remove('hidden');
      controlsCaptured.classList.add('hidden');
    } catch (err) {
      console.error('Camera error:', err);
      App.showToast('Camera niet beschikbaar. Upload een foto.', 'error');
    }
  }

  function stop() {
    if (stream) {
      stream.getTracks().forEach((t) => t.stop());
      stream = null;
    }
    video.srcObject = null;
    video.classList.add('hidden');
    viewfinder.classList.add('hidden');
  }

  function capture() {
    const w = video.videoWidth;
    const h = video.videoHeight;
    canvas.width = w;
    canvas.height = h;
    const ctx = canvas.getContext('2d');
    ctx.drawImage(video, 0, 0, w, h);

    const dataUrl = canvas.toDataURL('image/jpeg', 0.92);
    showPreview(dataUrl);
    stop();
    return dataUrl;
  }

  function showPreview(dataUrl) {
    imgPreview.src = dataUrl;
    imgPreview.classList.remove('hidden');
    cameraIdle.classList.add('hidden');
    video.classList.add('hidden');
    viewfinder.classList.add('hidden');
    controlsIdle.classList.add('hidden');
    controlsLive.classList.add('hidden');
    controlsCaptured.classList.remove('hidden');
  }

  function reset() {
    stop();
    imgPreview.src = '';
    imgPreview.classList.add('hidden');
    cameraIdle.classList.remove('hidden');
    controlsIdle.classList.remove('hidden');
    controlsLive.classList.add('hidden');
    controlsCaptured.classList.add('hidden');
  }

  // Dataurl → Blob
  function dataUrlToBlob(dataUrl) {
    const [header, data] = dataUrl.split(',');
    const mime = header.match(/:(.*?);/)[1];
    const binary = atob(data);
    const arr = new Uint8Array(binary.length);
    for (let i = 0; i < binary.length; i++) arr[i] = binary.charCodeAt(i);
    return new Blob([arr], { type: mime });
  }

  return { start, stop, capture, showPreview, reset, dataUrlToBlob };
})();
