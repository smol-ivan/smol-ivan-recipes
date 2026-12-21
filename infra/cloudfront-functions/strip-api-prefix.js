// CloudFront Function (cloudfront-js-2.0), viewer request of the /api/* behavior.
// The browser calls the API on the site's own origin under /api (no CORS); API Gateway and the
// app know nothing about that prefix, so drop it: /api/recipes/slug -> /recipes/slug.
// The query string is a separate field of the request and passes through untouched.
function handler(event) {
  const request = event.request;
  request.uri = request.uri.replace(/^\/api(?=\/)/, '');
  return request;
}
