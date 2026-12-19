// Static output: plain HTML, CSS and a little JS. Served from S3 + CloudFront.
import { defineConfig } from 'astro/config';

export default defineConfig({
  output: 'static',
  trailingSlash: 'ignore',
  build: { format: 'directory' },
});
