import { createSignal, onMount, onCleanup, Show } from 'solid-js';
import { language, connected, checkConnection, refreshAll, serverUrl, notice } from '../api';
import ServerPanel from './ServerPanel';

export default function TracenApp() {
  const [view, setView] = createSignal<'admin' | 'server'>('admin');
  let timer: number | undefined;

  onMount(() => {
    void refreshAll();
    timer = window.setInterval(() => { void checkConnection(); }, 4000);
  });
  onCleanup(() => { if (timer) window.clearInterval(timer); });

  return <div class="desktop-app">
    <header class="desktop-toolbar">
      <div class="desktop-brand"><img src="/icon.png" alt="" /><strong>UmaPS Admin · DMM</strong></div>
      <div class="desktop-actions">
        <button class={`desktop-tab ${view() === 'admin' ? 'selected' : ''}`} onClick={() => setView('admin')}>Panel Admin</button>
        <button class={`desktop-tab ${view() === 'server' ? 'selected' : ''}`} onClick={() => setView('server')}>Server &amp; Game</button>
      </div>
      <span class={`desktop-connection ${connected() ? 'online' : ''}`}><i />{connected() ? 'Panel terhubung' : 'Panel terputus'}</span>
    </header>
    <div class={`desktop-view-admin ${view() === 'admin' ? '' : 'desktop-view-hidden'}`}>
      <Show when={connected()} fallback={<div class="desktop-offline"><h1>Panel Admin</h1><p>Jalankan server terlebih dahulu untuk memuat akun dan fitur.</p><button class="desktop-tab selected" onClick={() => setView('server')}>Buka Server &amp; Game</button></div>}>
        <iframe title="Panel Admin UmaPS" class="desktop-frame" src={`${serverUrl()}/`} />
      </Show>
    </div>
    <div class={`desktop-view-server ${view() === 'server' ? '' : 'desktop-view-hidden'}`}>
      <main class="desktop-server"><ServerPanel language={language()} onStarted={() => { void refreshAll(); setView('admin'); }} /></main>
    </div>
    <Show when={notice()}>{n => <div class={`toast ${n().error ? 'toast-error' : ''}`}>{n().text}</div>}</Show>
  </div>;
}
