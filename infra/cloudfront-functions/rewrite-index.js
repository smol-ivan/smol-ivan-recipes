// CloudFront Function (cloudfront-js-2.0), viewer request of the default behavior (S3).
// Astro builds every page as <path>/index.html, and S3 behind Origin Access Control does not
// resolve index documents. Map directory-like URIs to their index.html:
//   /                 -> /index.html
//   /recetas/slug/    -> /recetas/slug/index.html
//   /recetas/slug     -> /recetas/slug/index.html
//   /_astro/app.js    -> unchanged (the last segment has an extension)
function handler(event) {
  const request = event.request;
  const uri = request.uri;

  if (uri.endsWith('/')) {
    request.uri = uri + 'index.html';
  } else if (!uri.slice(uri.lastIndexOf('/') + 1).includes('.')) {
    request.uri = uri + '/index.html';
  }

  return request;
}
