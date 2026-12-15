#!/usr/bin/env node
/**
 * Optional zero-dependency local HTTP server for the CityProg3 web inspector.
 *
 * Serves the repository root so the web client at /javascript/ can auto-load
 * ../definitions/*.json and quick-load ../saves/*.json.
 *
 * Usage:
 *   node javascript/serve.mjs [port]
 */

import http from 'node:http';
import fs from 'node:fs/promises';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const REPO_ROOT = path.resolve(__dirname, '..');

const MIME_TYPES = {
  '.html': 'text/html; charset=utf-8',
  '.css': 'text/css; charset=utf-8',
  '.js': 'application/javascript; charset=utf-8',
  '.mjs': 'application/javascript; charset=utf-8',
  '.json': 'application/json; charset=utf-8',
  '.svg': 'image/svg+xml',
  '.png': 'image/png',
  '.txt': 'text/plain; charset=utf-8',
};

function parsePort(argv) {
  const argPort = argv[2] && /^\d+$/.test(argv[2]) ? Number(argv[2]) : null;
  const envPort = process.env.PORT && /^\d+$/.test(process.env.PORT) ? Number(process.env.PORT) : null;
  return argPort || envPort || 8080;
}

async function listJsonFiles(subdir) {
  const dirPath = path.join(REPO_ROOT, subdir);
  try {
    const entries = await fs.readdir(dirPath, { withFileTypes: true });
    return entries
      .filter((e) => e.isFile() && e.name.toLowerCase().endsWith('.json'))
      .map((e) => ({
        name: e.name,
        path: `../${subdir}/${encodeURIComponent(e.name)}`,
      }))
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
  } catch {
    return [];
  }
}

export function createServer() {
  return http.createServer(async (req, res) => {
    try {
      const reqUrl = new URL(req.url || '/', 'http://127.0.0.1');
      let pathname = decodeURIComponent(reqUrl.pathname);

      if (pathname === '/') {
        res.writeHead(302, { Location: '/javascript/' });
        res.end();
        return;
      }

      if (pathname === '/api/files') {
        const [saves, definitions] = await Promise.all([
          listJsonFiles('saves'),
          listJsonFiles('definitions'),
        ]);
        const body = JSON.stringify({ saves, definitions }, null, 2);
        res.writeHead(200, {
          'Content-Type': 'application/json; charset=utf-8',
          'Cache-Control': 'no-cache',
        });
        res.end(body);
        return;
      }

      if (pathname.endsWith('/')) {
        pathname += 'index.html';
      }

      const resolved = path.resolve(REPO_ROOT, '.' + pathname);
      if (resolved !== REPO_ROOT && !resolved.startsWith(REPO_ROOT + path.sep)) {
        res.writeHead(403, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Forbidden');
        return;
      }

      const stat = await fs.stat(resolved);
      if (!stat.isFile()) {
        res.writeHead(404, { 'Content-Type': 'text/plain; charset=utf-8' });
        res.end('Not found');
        return;
      }

      const ext = path.extname(resolved).toLowerCase();
      const content = await fs.readFile(resolved);
      res.writeHead(200, {
        'Content-Type': MIME_TYPES[ext] || 'application/octet-stream',
        'Cache-Control': 'no-cache',
      });
      res.end(content);
    } catch (err) {
      const status = err && err.code === 'ENOENT' ? 404 : 500;
      res.writeHead(status, { 'Content-Type': 'text/plain; charset=utf-8' });
      res.end(status === 404 ? 'Not found' : 'Internal server error');
    }
  });
}

if (process.argv[1] && path.resolve(process.argv[1]) === __filename) {
  const port = parsePort(process.argv);
  const host = process.env.HOST || '127.0.0.1';
  const server = createServer();
  server.listen(port, host, () => {
    console.log(`CityProg3 Inspector listening at http://${host}:${port}/javascript/`);
  });
}
