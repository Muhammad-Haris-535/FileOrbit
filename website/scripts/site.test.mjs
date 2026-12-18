import { existsSync, readFileSync } from 'node:fs';
import { test } from 'node:test';
import assert from 'node:assert/strict';
const root=new URL('../',import.meta.url);
const content=JSON.parse(readFileSync(new URL('data/content.json',root),'utf8'));
test('image and PDF features have individual explanations',()=>{
  assert.deepEqual(content.groups.map(g=>g.id),['image','pdf','extra']);
  for(const group of content.groups){
    assert.ok(group.features.length>=6);
    const names=group.features.map(f=>f.title);
    assert.equal(new Set(names).size,names.length);
    for(const f of group.features){
      assert.ok(f.summary.length>14);
      assert.ok(f.details.length>15);
    }
  }
});
test('synthetic visual assets are portable and complete in the static export',()=>{
  assert.ok(content.gallery.length>=8);
  for(const shot of content.gallery){
    assert.match(shot.media,/^\.\/media\/[\w-]+\.webp$/);
    assert.ok(shot.description && shot.width && shot.height);
    assert.ok(existsSync(new URL('dist/'+shot.media,root)),shot.media);
  }
  const html=readFileSync(new URL('dist/index.html',root),'utf8');
  assert.match(html,/<title>FileOrbit \| Image and PDF Tools for Windows<\/title>/);
  assert.ok(existsSync(new URL('dist/.nojekyll',root)));
  const bundle=html.match(/src="(\.\/_expo\/[^"]+\.js)"/)?.[1];
  assert.ok(bundle, 'static bundle reference should be relative');
  assert.ok(existsSync(new URL('dist/'+bundle,root)),bundle);
  assert.ok(existsSync(new URL('dist/media/fileorbit.png',root)));
});
