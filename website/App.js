import React, { useEffect, useRef, useState } from 'react';
import { Image, Text, View } from 'react-native';
import './site.css';
import content from './data/content.json';

const ART = './media/fileorbit.png';
const VERSION = '0.2.7';
const groupInfo = {
  image: { label: 'Images', icon: 'image' },
  pdf: { label: 'PDFs', icon: 'document' },
  extra: { label: 'File workflows', icon: 'folder' },
};
const paths = {
  windows: 'M3 12V5l8-1v8H3Zm10 0V3.8L21 3v9h-8ZM3 14h8v8l-8-1v-7Zm10 0h8v9l-8-.8V14Z',
  image: 'M4 4h16v16H4z M4 16l5-5 4 4 3-3 4 4 M15 8h.01',
  document: 'M6 3h8l4 4v14H6z M14 3v5h4 M9 12h6 M9 16h6',
  folder: 'M3 7a2 2 0 0 1 2-2h4l2 3h8a2 2 0 0 1 2 2v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2z',
  lock: 'M6 11h12v10H6z M8 11V7a4 4 0 0 1 8 0v4 M12 15v2',
  expand: 'M9 4H4v5 M15 4h5v5 M4 15v5h5 M20 15v5h-5',
  close: 'm6 6 12 12 M18 6 6 18',
  left: 'm15 6-6 6 6 6',
  right: 'm9 6 6 6-6 6',
  menu: 'M4 7h16 M4 12h16 M4 17h16',
  checkbox: 'M20 11v8a2 2 0 0 1-2 2H6a2 2 0 0 1-2-2V6a2 2 0 0 1 2-2h8 M11 12l3 3 7-8',
};
function Glyph({ name, size = 20 }) {
  return <svg width={size} height={size} viewBox="0 0 24 24" fill={name === 'windows' ? 'currentColor' : 'none'} stroke={name === 'windows' ? 'none' : 'currentColor'} strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"><path d={paths[name]} /></svg>;
}
function secureLink(raw) {
  if (!raw) return '';
  try {
    const url = new URL(raw);
    return url.protocol === 'https:' && !url.username && !url.password ? url.href : '';
  } catch { return ''; }
}
const staticRelease = globalThis.__FILEORBIT_RELEASE__ || {};
const repoURL = secureLink(staticRelease.repoURL || process.env.EXPO_PUBLIC_REPOSITORY_URL || process.env.EXPO_PUBLIC_REPO_URL);
const downloadURL = secureLink(staticRelease.downloadURL || process.env.EXPO_PUBLIC_DOWNLOAD_URL);
const privateDownload = (staticRelease.downloadAccess || process.env.EXPO_PUBLIC_DOWNLOAD_ACCESS) === 'private' || (downloadURL && new URL(downloadURL).hostname === 'chatgpt.com');
const downloadLabel = privateDownload ? 'Open installer in Library' : 'Download for Windows';

function ImageWithAlt({ source, alt, contain=false, eager=false }) {
  return <Image accessibilityRole="image" accessibilityLabel={alt} source={{ uri: source }} resizeMode={contain ? 'contain' : 'cover'} style={{width:'100%',height:'100%'}} loading={eager ? 'eager' : 'lazy'} />;
}
function Brand() {
  return <a href="#top" className="brand" aria-label="FileOrbit home">
    <Image source={{uri: ART}} alt="" style={{width:32,height:32}}/>
    <Text dataSet={{ layout: "brand-text" }}>FileOrbit</Text>
  </a>;
}
function External({children, href, className='action action-secondary'}) {
  return <a href={href} className={className} target="_blank" rel="noopener noreferrer">{children}</a>;
}
function Nav() {
  const [open, setOpen] = useState(false);
  const toggle = useRef(null);
  return <header className="header" onKeyDown={event => { if (event.key === 'Escape' && open) { setOpen(false); toggle.current?.focus(); } }}>
    <a className="skip" href="#main">Skip to content</a>
    <div className="shell nav-layout">
      <Brand />
      <button ref={toggle} className="menu-toggle icon-btn" type="button" aria-controls="main-nav" aria-expanded={open} aria-label={open ? 'Close navigation' : 'Open navigation'} onClick={() => setOpen(!open)}><Glyph name={open ? 'close' : 'menu'}/></button>
      <nav id="main-nav" className={open ? 'nav-links open' : 'nav-links'} aria-label="Primary">
        <a href="#toolkit" onClick={() => setOpen(false)}>Toolkit</a>
        <a href="#screenshots" onClick={() => setOpen(false)}>Screenshots</a>
        <a href="#faq" onClick={() => setOpen(false)}>FAQs</a>
        {repoURL && <External className="repo-link" href={repoURL}>GitHub</External>}
        <a href="#download" className="action action-nav" onClick={() => setOpen(false)}><Glyph name="windows" size={16}/> Windows app</a>
      </nav>
    </div>
  </header>;
}
function Hero() {
  return <section className="hero" aria-labelledby="hero-title">
    <div className="shell hero-layout">
      <View dataSet={{ layout: "hero-copy" }}>
        <div className="release-chip"><Glyph name="windows" size={15}/><span>Windows desktop app</span><b>v{VERSION}</b></div>
        <h1 id="hero-title">Your file tools.<br/><span>One right-click away.</span></h1>
        <p>Convert images, organize PDFs, copy text from a photo, or ZIP a folder. FileOrbit puts the tools right where your files already are: Windows File Explorer.</p>
        <div className="actions">
          <a href="#download" className="action action-primary"><Glyph name="windows" size={18}/> Get FileOrbit</a>
          <a href="#toolkit" className="action action-secondary">Explore the tools</a>
        </div>
        <div className="hero-facts"><Glyph name="lock" size={16}/> <span>Local processing. No file uploads.</span></div>
      </View>
      <figure className="hero-frame">
        <div className="figure-bar"><span className="figure-label"><Glyph name="image" size={17}/> FileOrbit in Explorer</span><span className="figure-badge">Image tools</span></div>
        <div className="wheel-stage">
          <div className="wheel-edge" style={{aspectRatio:'1'}}>
            <ImageWithAlt source="./media/image-wheel.webp" alt="FileOrbit circular image action wheel with Make PDF, Read image text, and image trim and resize tools." eager />
          </div>
        </div>
        <figcaption><span>FileOrbit's right-click wheel</span><span>Sample-file capture</span></figcaption>
      </figure>
    </div>
  </section>;
}
const routes = [
  {title:'Right-click a file', copy:'Start in File Explorer with an image, a PDF, or a folder.'},
  {title:'Choose an action', copy:'Read the label and hover in the wheel to see what the action does.'},
  {title:'Save the result', copy:'Pick an output when prompted. Folder ZIP creates an archive beside the original folder.'},
];
function IntroStrip() {
  return <section aria-label="How FileOrbit works" className="workflow">
    <div className="shell workflow-layout">
      {routes.map((item,i) => <View dataSet={{ layout: "step" }} key={item.title}><span className="step-icon"><Glyph name={['folder','checkbox','document'][i]} size={19}/></span><div><h2>{item.title}</h2><p>{item.copy}</p></div></View>)}
    </div>
  </section>;
}
function SectionIntro({kicker,title,body,id}) {
  return <div className="section-intro"><Text dataSet={{ layout: "eyebrow" }}>{kicker}</Text><h2 id={id}>{title}</h2><p>{body}</p></div>;
}
function Toolkit() {
  const [selected, setSelected] = useState('image');
  const tabs = useRef({});
  const groups = content.groups || [];
  const active = groups.find(group => group.id === selected) || groups[0];
  return <section id="toolkit" className="section shell" aria-labelledby="toolkit-title">
    <SectionIntro kicker="The toolkit" title="A tool for what you need to do." body="Choose a file type to see what each action does, what it creates, and where there are limits." id="toolkit-title"/>
    <div role="tablist" aria-label="FileOrbit feature categories" className="tabs">
      {groups.map((group,i) => <button type="button" role="tab" id={'tab-' + group.id} aria-controls="tools-panel" aria-selected={active?.id === group.id} tabIndex={active?.id === group.id ? 0 : -1} ref={el => {tabs.current[group.id]=el;}} key={group.id} onClick={() => setSelected(group.id)} onKeyDown={e => {
        const next = e.key === 'ArrowLeft' ? (i + groups.length - 1) % groups.length : e.key === 'ArrowRight' ? (i + 1) % groups.length : e.key === 'Home' ? 0 : e.key === 'End' ? groups.length - 1 : -1;
        if (next >= 0) { e.preventDefault(); const id=groups[next].id; setSelected(id); tabs.current[id]?.focus(); }
      }}><Glyph size={18} name={groupInfo[group.id]?.icon || 'folder'}/>{groupInfo[group.id]?.label || group.title}</button>)}
    </div>
    {active && <div role="tabpanel" id="tools-panel" aria-labelledby={'tab-'+active.id} className="tool-panel" tabIndex={0}>
      <div className="tool-panel-heading"><div><h3>{active.title}</h3><p>{active.description}</p></div><span className="tool-count">{active.features.length} {active.features.length === 1 ? 'tool' : 'tools'}</span></div>
      <div className="features">
        {active.features.map(item => <View dataSet={{ layout: "feature" }} key={item.title}>
          <span className="feature-icon"><Glyph name={groupInfo[active.id]?.icon || 'folder'} size={17}/></span>
          <div><h4>{item.title}</h4><p>{item.summary}</p>
            {(item.details || item.limitation) && <details><summary>How it works</summary>{item.details && <p className="feature-detail">{item.details}</p>}{item.limitation && <p className="feature-note">{item.limitation}</p>}</details>}
          </div>
        </View>)}
      </div>
    </div>}
  </section>;
}
function Gallery() {
  const items = content.gallery || [];
  const [current, setCurrent] = useState(0);
  const [expanded, setExpanded] = useState(false);
  const dialog = useRef(null);
  const enlarge = useRef(null);
  const thumb = useRef({});
  if (items.length === 0) return null;
  const move = next => setCurrent((next + items.length) % items.length);
  const item = items[current] || items[0];
  const media = item.media || item.src;
  const width = item.width || 440;
  const height = item.height || 440;
  const label = item.alt || item.title;
  const closeModal = () => {
    if (dialog.current?.open) dialog.current.close();
    setExpanded(false);
    enlarge.current?.focus();
  };
  return <section id="screenshots" className="gallery-section section" aria-labelledby="gallery-title">
    <div className="shell">
      <SectionIntro kicker="Screenshots" title="See FileOrbit at work." body="Explore the wheel, conversion dialogs, and finished results on real sample files." id="gallery-title" />
      <div className="gallery">
        <div className="gallery-showcase">
          <figure className="gallery-main">
            <div className="gallery-image"><div style={{ width:'100%', maxWidth:Math.min(width,740), aspectRatio: width/height }}><ImageWithAlt source={media} alt={label} contain /></div></div>
            <figcaption><div><Text dataSet={{ layout: "gallery-kicker" }}>{groupInfo[item.category]?.label || item.category || 'FileOrbit'}</Text><h3>{item.title}</h3><p>{item.description || item.caption}</p></div>
              <button className="icon-btn expand" ref={enlarge} type="button" aria-label={'Enlarge '+item.title} onClick={() => { if (dialog.current && !dialog.current.open) { dialog.current.showModal(); setExpanded(true); } }}><Glyph name="expand"/></button>
            </figcaption>
          </figure>
          <div className="gallery-nav"><button className="icon-btn" type="button" aria-label="Previous screenshot" onClick={() => move(current-1)}><Glyph name="left"/></button><span aria-live="polite">{current+1} of {items.length}</span><button className="icon-btn" type="button" aria-label="Next screenshot" onClick={() => move(current+1)}><Glyph name="right"/></button></div>
        </div>
        <div className="gallery-picks" aria-label="Choose a screenshot">
          {items.map((shot,index) => <button className={current === index ? 'gallery-pick selected' : 'gallery-pick'} ref={el => {thumb.current[index]=el;}} key={shot.id || shot.title} type="button" aria-pressed={current === index} onClick={() => move(index)}>
            <span className="thumb"><ImageWithAlt source={shot.media || shot.src} alt="" contain /></span><span>{shot.title}</span>
          </button>)}
        </div>
      </div>
      <p className="gallery-disclosure">Sample-file views from the FileOrbit application renderer and test sessions.</p>
      <dialog ref={dialog} onClose={() => {setExpanded(false); enlarge.current?.focus();}} aria-labelledby="lightbox-title" className="lightbox" onClick={e => {if(e.target===dialog.current) closeModal();}}>
        {expanded && <div className="lightbox-inner">
          <div className="lightbox-top"><h3 id="lightbox-title">{item.title}</h3><button type="button" className="icon-btn" autoFocus onClick={closeModal} aria-label="Close enlarged screenshot"><Glyph name="close"/></button></div>
          <img src={media} alt={label} />
        </div>}
      </dialog>
    </div>
  </section>;
}
function FAQ() {
  return <section className="section shell faq" id="faq" aria-labelledby="faq-title">
    <SectionIntro kicker="Good to know" title="Before you install." body="Answers about privacy, compatibility, and file conversions." id="faq-title"/>
    <div className="faq-list">
      {(content.faq || []).map(({question,answer}) => <details key={question}><summary><span>{question}</span><span className="plus" aria-hidden="true"/></summary><p>{answer}</p></details>)}
    </div>
  </section>;
}
function Download() {
  return <section id="download" className="section shell" aria-labelledby="download-title">
    <div className="download-panel">
      <div><span className="eyebrow">Windows desktop app</span><h2 id="download-title">Get FileOrbit.</h2>
        <p>Version {VERSION} · Windows 10 and 11 · x64</p>
        <p className="install-note">On Windows 11, the command may be under <strong>Show more options</strong>. The current installer is unsigned, so Windows may display a security warning.</p>
      </div>
      <div className="download-choice">
        {downloadURL ? <External href={downloadURL} className="action action-primary"><Glyph name="windows" size={19}/>{downloadLabel}</External> : <p className="release-notice">A download link is not available on this site yet.</p>}
        {privateDownload && <p className="private-note">This installer is in the owner's ChatGPT Library. Access requires the owner account.</p>}
        {repoURL && <External href={repoURL}>View the repository</External>}
      </div>
    </div>
  </section>;
}
export default function App() {
  useEffect(() => { if (typeof document !== 'undefined') document.title = 'FileOrbit | Image and PDF Tools for Windows'; }, []);
  return <div id="top" className="site"><Nav/><main id="main" tabIndex={-1}><Hero/><IntroStrip/><Toolkit/><Gallery/><FAQ/><Download/></main>
    <footer className="footer"><div className="shell footer-layout"><Brand/><p>A local Windows desktop utility for images, PDFs, and folders.</p><a href="#top">Back to top</a></div></footer>
  </div>;
}
