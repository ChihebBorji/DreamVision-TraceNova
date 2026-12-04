import { TraceNova } from './TraceNova';
import { createRoot } from 'react-dom/client';
import { useState } from 'react';
import { QueryClientProvider, useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { ReactQueryDevtools } from '@tanstack/react-query-devtools';
import { api, ApiError } from './api/client';
import { queryClient } from './query/client';
import { installBrowserCollector } from './collector/browser';
import './style.css';
type Dream = {id:string; title:string; theme:string; description:string; created_at:string};
type Health = {status:string;version:string;database:string};
installBrowserCollector();
function App(){
  const client=useQueryClient();
  const [theme,setTheme]=useState('space');
  const health=useQuery({queryKey:['health'],queryFn:()=>api<Health>('/health')});
  const dreams=useQuery({queryKey:['dreams'],queryFn:()=>api<Dream[]>('/dreams')});
  const create=useMutation({mutationFn:()=>api<Dream>('/dreams',{theme},'POST'),onSuccess:()=>client.invalidateQueries({queryKey:['dreams']})});
  const [demoToken,setDemoToken]=useState('');
  const demo=useMutation({mutationKey:['sql-demo'],mutationFn:()=>api('/demo/sql-error',undefined,'POST',demoToken)});
  const trace=demo.error instanceof ApiError ? demo.error.traceId : null;
  return <main><header><span className="eyebrow">MUSEE DE L'INNOVATION / 2046</span><h1>DreamVision <span>2046</span></h1><p>Imaginez une technologie qui transforme les rêves en souvenirs. Simulation fictive, sans données cérébrales réelles.</p><p className="pill">TraceNova • {health.data?.status === 'ok'?'API connectée':health.isError?'API indisponible':'Connexion…'}</p></header><section><h2>Dream Laboratory</h2><label>Univers <select value={theme} onChange={e=>setTheme(e.target.value)}><option value="space">Espace</option><option value="nature">Nature</option><option value="future">Futur</option><option value="ocean">Océan</option></select></label><button disabled={create.isPending} onClick={()=>create.mutate()}>Simuler un rêve</button>{create.isError && <p role="alert">Création échouée</p>}{create.isSuccess && <p>Rêve simulé enregistré.</p>}</section><section><h2>Galerie</h2>{dreams.isPending?<p>Chargement…</p>:dreams.isError?<p>Galerie indisponible</p>:dreams.data?.length?dreams.data.map(d=><article key={d.id}><strong>{d.title}</strong><p>{d.description}</p></article>):<p>Aucun rêve pour le moment.</p>}</section>{(import.meta.env.DEV || import.meta.env.VITE_DEMO_ENABLED === "1") && <section className="lab"><span className="eyebrow">TRACENOVA / TEST LOCAL</span><h2>Trois erreurs, une trace</h2><p>Déclencher une violation SQL réelle et observer l'échec HTTP puis TanStack Query.</p><div className="actions">{!import.meta.env.DEV&&<input type="password" aria-label="Jeton administrateur" placeholder="Jeton administrateur" value={demoToken} onChange={e=>setDemoToken(e.target.value)}/>}<button disabled={demo.isPending || (!import.meta.env.DEV && !demoToken)} onClick={()=>demo.mutate()}>Déclencher erreur SQL</button><button onClick={()=>setTimeout(()=>{throw new Error('Controlled browser test');},0)}>Erreur JavaScript</button><button onClick={()=>{void Promise.reject(new Error('Controlled rejection'));}}>Promesse rejetée</button><button onClick={()=>{void health.refetch();}}>Vérifier le service</button></div>{demo.isPending&&<p>Test en cours…</p>}{demo.isError&&<div role="alert"><strong>Mutation échouée : {demo.error.message}</strong><p>Trace ID : <code>{trace??'indisponible'}</code></p><p>Consultez TraceNova pour confirmer la collecte des trois couches.</p></div>}</section>}<footer>DreamVision × TraceNova — Detect. Trace. Resolve.</footer></main>;
}
createRoot(document.getElementById('root')!).render(<QueryClientProvider client={queryClient}>{window.location.pathname.replace(/\/$/, '') === '/tracenova' ? <TraceNova/> : <><App/><a className="tn-entry-link" href="/tracenova">◎ TraceNova</a></>}{import.meta.env.DEV&&<ReactQueryDevtools initialIsOpen={false}/>}</QueryClientProvider>);
