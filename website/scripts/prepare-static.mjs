import fs from 'node:fs/promises';
const target = new URL('../dist/index.html', import.meta.url);
let html = await fs.readFile(target, 'utf-8');
html = html.replace(/(["'])\/(?=_(?:expo)\/|favicon\.ico(?:[?"'])|assets\/)/g, '$1./');
const title = 'FileOrbit | Image and PDF Tools for Windows';
if (/<title>[\s\S]*?<\/title>/i.test(html)) html = html.replace(/<title>[\s\S]*?<\/title>/i, '<title>'+title+'</title>');
else html = html.replace('</head>', '<title>'+title+'</title></head>');
const description = 'FileOrbit brings offline image tools, PDF tools, OCR and folder ZIP creation to the Windows File Explorer right-click menu.';
const meta = [
  '<meta name="description" content="'+description+'">',
  '<meta name="theme-color" content="#090f1c">',
  '<meta property="og:type" content="website">',
  '<meta property="og:title" content="'+title+'">',
  '<meta property="og:description" content="'+description+'">',
].join('\n');
const release = {
  repoURL: process.env.EXPO_PUBLIC_REPOSITORY_URL || process.env.EXPO_PUBLIC_REPO_URL || '',
  downloadURL: process.env.EXPO_PUBLIC_DOWNLOAD_URL || '',
  downloadAccess: process.env.EXPO_PUBLIC_DOWNLOAD_ACCESS || '',
};
const configJson = JSON.stringify(release).replace(/</g, '\\u003c');
let releaseConfig = '';
if (release.repoURL || release.downloadURL) {
  await fs.writeFile(new URL('../dist/fileorbit-release.js', import.meta.url),
    'window.__FILEORBIT_RELEASE__='+configJson+';\n');
  releaseConfig = '<script src="./fileorbit-release.js"></script>\n';
}
html = html.replace('</head>', meta+'\n'+releaseConfig+'</head>');
await fs.writeFile(target, html);
await fs.writeFile(new URL('../dist/.nojekyll', import.meta.url), '');
