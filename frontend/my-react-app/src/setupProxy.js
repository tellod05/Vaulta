const { createProxyMiddleware } = require('http-proxy-middleware');

/**
 * CRA dev server: forward browser same-origin /api/* to FastAPI so fetch() avoids
 * cross-origin + loopback issues (common "Failed to fetch" when API is 127.0.0.1:8001).
 */
module.exports = function setupProxy(app) {
  const target = process.env.REACT_APP_PROXY_TARGET || 'http://127.0.0.1:8001';
  app.use(
    '/api',
    createProxyMiddleware({
      target,
      changeOrigin: true,
      logLevel: 'warn',
    }),
  );
};
