import { useEffect, useRef, useState, type ReactNode } from 'react'
import { createRoot } from 'react-dom/client'
import { createCampusScene } from './campusScene'
import { DATA_URL, LAYERS, PUBLIC_SITE, loadCampus, type Building, type CampusData, type LayerVisibility, type PhotoView } from './data'
import './style.css'

type Scene = Awaited<ReturnType<typeof createCampusScene>>
type IconName = 'land' | 'stack' | 'search' | 'building' | 'library' | 'arrow' | 'plus' | 'minus' |
  'home' | 'top' | 'info' | 'external' | 'pin' | 'mouse' | 'hand' | 'close'

const strokes: Record<IconName, ReactNode> = {
  land: <><path d="M2.8 14.7 7 8.8l4 3.8L15.8 5l5.4 9.7M3 18.7h18"/><path d="m13.5 9 2.3 1.8 2-2"/></>,
  stack: <><path d="m3 9 9-5 9 5-9 5-9-5Zm0 4 9 5 9-5M3 17l9 5 9-5"/></>,
  search: <><circle cx="10.5" cy="10.5" r="5.6"/><path d="m15 15 4.5 4.5"/></>,
  building: <><path d="M3 20h18M5.7 20V9L12 4l6.3 5v11M9.2 20v-4.2h5.6V20M9.1 11h.1m5.6 0h.1"/></>,
  library: <><path d="M4 20h16M5 8l7-4 7 4v2H5Zm2 2v7m5-7v7m5-7v7M5 17h14"/></>,
  arrow: <path d="m9 6 6 6-6 6"/>,
  plus: <path d="M12 5v14M5 12h14"/>,
  minus: <path d="M5 12h14"/>,
  home: <><path d="M4 11 12 4l8 7m-2 0v8H6v-8m4 8v-5h4v5"/></>,
  top: <><path d="M4 8V4h4m8 0h4v4M4 16v4h4m8 0h4v-4"/><circle cx="12" cy="12" r="3.2"/></>,
  info: <><circle cx="12" cy="12" r="8.3"/><path d="M12 11v5m0-8h.1"/></>,
  external: <><path d="M14 4h6v6m0-6-9 9m7 0v6H5V6h6"/></>,
  pin: <><path d="M19 10c0 5-7 10-7 10S5 15 5 10a7 7 0 1 1 14 0Z"/><circle cx="12" cy="10" r="2.1"/></>,
  mouse: <><rect x="7" y="3" width="10" height="18" rx="5"/><path d="M12 6v4"/></>,
  hand: <path d="M8 12V6a1.3 1.3 0 0 1 2.6 0v5-7a1.3 1.3 0 0 1 2.6 0v7-5a1.3 1.3 0 0 1 2.6 0v5-3a1.3 1.3 0 0 1 2.6 0v6c0 3.5-2 6-5.8 6-2.8 0-4.1-1.4-5.6-3.2l-2-3.1a1.4 1.4 0 0 1 2.3-1.6l1 1"/>,
  close: <path d="m6 6 12 12M18 6 6 18"/>,
}

function Icon({ name, size = 18 }: { name: IconName; size?: number }) {
  return <svg aria-hidden="true" width={size} height={size} viewBox="0 0 24 24"
    fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round">{strokes[name]}</svg>
}

const nameStorageKey = 'scau-campus.building-names.v1'

function savedNames(): Record<string, string> {
  try {
    const stored: unknown = JSON.parse(localStorage.getItem(nameStorageKey) ?? '{}')
    if (stored === null || typeof stored !== 'object' || Array.isArray(stored)) return {}
    return Object.fromEntries(Object.entries(stored).filter(([, value]) =>
      typeof value === 'string' && value.trim() && value.length <= 80))
  } catch { return {} }
}

function BuildingDetail({ building, focus, edit, originalName }: {
  building: Building; focus: () => void; edit: () => void; originalName?: string
}) {
  return <section className="building-detail" aria-label="建筑详情">
    <div className="detail-top">
      <div className="detail-icon"><Icon name={building.kind === '图书馆' ? 'library' : 'building'} size={20}/></div>
      <div><div className="detail-kind">{building.kind}</div><h3>{building.label}</h3></div>
      <a className="icon-button source-button" href={building.source_url} target="_blank" rel="noreferrer" title="查看建筑原始数据">
        <Icon name="external" size={15}/><span className="sr-only">查看建筑原始数据</span>
      </a>
    </div>
    {originalName && <p className="detail-provenance">资料名称 · {originalName}</p>}
    {building.name_confidence && <p className="detail-provenance">名称来源 · {building.name_confidence}</p>}
    {building.place_type !== 'sport' && building.place_type !== 'underground' && <dl className="heights">
      <div><dt>建筑高度</dt><dd><strong>{building.height_m}</strong> 米</dd></div>
      <div><dt>来源分级</dt><dd><span className="grade">{building.height_class}</span>{building.height_class === 'A' ?
        (building.height_source === 'designer_reported' ? '设计方公布' : building.height_source === 'published' ?
          '校方公布' : '地图直接记载') :
        building.height_class === 'B' && building.floors ? `${building.floors} 层推算` :
        building.height_class === 'C' && building.place_type !== 'landmark' ? '类型暂估' : building.height_confidence}</dd></div>
    </dl>}
    {building.place_type !== 'sport' && building.place_type !== 'underground' && <p className="detail-provenance">{building.height_reference_url
      ? <a href={building.height_reference_url} target="_blank" rel="noreferrer">{building.height_confidence}</a>
      : building.height_confidence} · {building.asset ? 'Blender GLB' : '轮廓三维体块'}{building.photo_reference && ' · 照片参考屋面'}</p>}
    {building.appearance_reference_url && <p className="detail-provenance"><a href={building.appearance_reference_url}
      target="_blank" rel="noreferrer">建筑照片与形态资料</a></p>}
    {building.evidence?.map(reference => <p className="detail-provenance" key={reference.url + reference.view}>
      <a href={reference.url} target="_blank" rel="noreferrer">{reference.title}</a>
      {reference.published && ` · 发布 ${reference.published}`}
    </p>)}
    {building.facade_source && <p className="detail-provenance">{building.facade_rows} 层立面表达 · {building.facade_source}</p>}
    {building.photo_note && <p className="detail-provenance">{building.photo_note}</p>}
    <div className="detail-end"><code>{building.building_id}</code><button type="button" onClick={edit}>改名</button><button type="button" onClick={focus}>
      在沙盘定位 <Icon name="arrow" size={12}/></button></div>
  </section>
}

const initialId = 'osm:way:205503549'
const allLayers = { roads: true, green: true, water: true, sports: true, public: true, details: true }
const variant = new URLSearchParams(location.search).get('view')
const pilotView = variant === 'pilot'
const baselineView = variant === 'baseline'
const photoView = variant === 'photo'
const parcels = ['全部地块', '西侧地块', '中部地块', '东侧地块']

declare global {
  interface Window {
    campusPrototype?: {
      inspect: () => ReturnType<Scene['inspect']> & { selectionMethod: string }
      screenPoint: Scene['screenPoint']
    }
  }
}

function App() {
  const [data, setData] = useState<CampusData>()
  const [sharedScene, setSharedScene] = useState(PUBLIC_SITE)
  const [error, setError] = useState('')
  const [ready, setReady] = useState(false)
  const [selected, setSelected] = useState(initialId)
  const [photo, setPhoto] = useState<PhotoView>()
  const [query, setQuery] = useState('')
  const [parcel, setParcel] = useState(0)
  const [layers, setLayers] = useState<LayerVisibility>(allLayers)
  const [names, setNames] = useState(savedNames)
  const [editName, setEditName] = useState('')
  const [nameError, setNameError] = useState('')
  const host = useRef<HTMLDivElement>(null)
  const info = useRef<HTMLDialogElement>(null)
  const gateGallery = useRef<HTMLDialogElement>(null)
  const nameEditor = useRef<HTMLDialogElement>(null)
  const scene = useRef<Scene | null>(null)
  const pins = useRef(new Map<string, HTMLButtonElement>())
  const selectionMethod = useRef('initial')

  function select(id: string, method: string) {
    selectionMethod.current = method
    setSelected(id)
  }

  useEffect(() => {
    const controller = new AbortController()
    const viewFile = pilotView ? 'campus.json' : baselineView ? 'full-campus.json' : photoView ? 'photo-campus.json' : 'phase7-campus.json'
    loadCampus(viewFile, controller.signal)
      .then(result => {
        if (!controller.signal.aborted) {
          setSharedScene(result.shared)
          setData(result.data)
        }
      })
      .catch((reason: unknown) => {
        if (!controller.signal.aborted) setError(String(reason))
      })
    return () => controller.abort()
  }, [])

  useEffect(() => {
    if (!host.current || !data) return
    let cancelled = false
    const element = host.current
    createCampusScene(element, data, pins.current, id => select(id, 'raycaster'))
      .then(instance => {
        if (cancelled) {
          instance.dispose()
          return
        }
        scene.current = instance
        window.campusPrototype = { inspect: () => ({ ...instance.inspect(), selectionMethod: selectionMethod.current }),
          screenPoint: instance.screenPoint }
        setReady(true)
      })
      .catch((reason: unknown) => { if (!cancelled) setError(String(reason)) })
    return () => {
      cancelled = true
      scene.current?.dispose()
      scene.current = null
      delete window.campusPrototype
    }
  }, [data])
  useEffect(() => { if (ready) scene.current?.setSelected(photo ? '' : selected) }, [ready, selected, photo])
  useEffect(() => { if (ready) scene.current?.setLayers(layers) }, [ready, layers])

  const entries = [...(data?.buildings ?? []), ...(data?.places ?? [])].map(building => {
    const custom = names[building.building_id]
    return custom ? { ...building, label: custom, aliases: [...(building.aliases ?? []), building.label] } : building
  })
  const active = entries.find(building => building.building_id === selected)
  const original = names[selected] ? [...(data?.buildings ?? []), ...(data?.places ?? [])].find(row => row.building_id === selected)?.label : undefined
  function startRename() {
    if (!active) return
    setEditName(active.label)
    setNameError('')
    nameEditor.current?.showModal()
  }
  function saveName(restore = false) {
    if (!active) return
    const text = editName.trim()
    if (!restore && (!text || text.length > 80)) {
      setNameError('请输入 1 到 80 个字符的名称。')
      return
    }
    const next = { ...names }
    if (restore) delete next[active.building_id]
    else next[active.building_id] = text
    try { localStorage.setItem(nameStorageKey, JSON.stringify(next)) }
    catch {
      setNameError('浏览器无法保存名称，请允许当前页面使用本地存储。')
      return
    }
    setNames(next)
    nameEditor.current?.close()
    scene.current?.refreshLabels()
  }
  const term = query.trim().toLocaleLowerCase('zh-CN')
  const inParcel = entries.filter(building => !parcel || building.parcel === parcel)
  const matches = inParcel.filter(building =>
    `${building.label} ${building.name} ${building.building_id} ${building.kind} ${building.aliases?.join(' ') ?? ''}`.toLocaleLowerCase('zh-CN').includes(term))
  const listed = term || parcel || pilotView ? matches : matches.filter(building => building.featured)
  const displayed = listed.slice(0, 55)
  const mapLabels = entries.filter(building => pilotView || building.featured || building.building_id === selected)
  function navigate(building: Building) {
    setPhoto(undefined)
    select(building.building_id, 'list')
    if (!pilotView || term) scene.current?.focus(building.building_id)
  }
  function reset(top = false) {
    setPhoto(undefined)
    scene.current?.reset(top)
  }
  function showPhoto(id: string) {
    const view = data?.photo_views?.find(item => item.id === id)
    if (!view) {
      reset()
      return
    }
    if (view.scope === 'campus') select(view.building_id, 'photo')
    scene.current?.goToPhoto(view)
    setPhoto(view)
  }

  return <>
    <header className="topbar">
      <a href="?" className="brand" aria-label="华南农业大学沙盘首页">
        <span className="brand-mark"><Icon name="land" size={25}/></span>
        <span className="brand-text"><strong>华南农业大学</strong><span>SOUTH CHINA AGRICULTURAL UNIVERSITY</span></span>
      </a>
      <div className="top-actions">
        <span className="prototype-status"><i/> {pilotView ? '五栋试点' : '完整校园'}</span>
        <a className="view-link" href={pilotView || baselineView ? '?' : '?view=baseline'}>{pilotView || baselineView ? '照片重建版' : '此前全校版'}</a>
        {baselineView && <a className="view-link" href="?view=pilot">五栋试点</a>}
        {Boolean(data?.gate_references?.length) && <button className="info-button gate-toggle" type="button"
          onClick={() => gateGallery.current?.showModal()}>校门参考</button>}
        <button className="info-button" type="button" onClick={() => info.current?.showModal()}><Icon name="info" size={17}/>
          <span>数据说明</span></button>
      </div>
    </header>
    <main className="workspace">
      <section className={photo ? 'stage photo-stage' : 'stage'} aria-label="校园沙盘">
        <div className="canvas-host" ref={host}/>
        {!photo && <div className="map-heading">
          <div className="location"><Icon name="pin" size={14}/> 广州 · 五山校部</div>
          <h1>五山校园沙盘</h1>
          <p>{pilotView ? '第三教学楼与图书馆片区' : '五山校部 · 三个已获取地块'}</p>
        </div>}
        <div className="map-controls" aria-label="视角控制">
          <button type="button" className="compass" aria-label="正北俯视" title="正北俯视" onClick={() => reset(true)}>
            <b>N</b><span className="compass-arrow"/></button>
          <div className="control-stack">
            <button type="button" aria-label="放大" title="放大" onClick={() => scene.current?.zoom(.78)}><Icon name="plus"/></button>
            <button type="button" aria-label="缩小" title="缩小" onClick={() => scene.current?.zoom(1.28)}><Icon name="minus"/></button>
            <button type="button" aria-label="恢复 45° 鸟瞰" title="恢复 45° 鸟瞰" onClick={() => reset()}><Icon name="home"/></button>
          </div>
        </div>
        <div className="map-labels">
          {mapLabels?.map(building => <button type="button" key={building.building_id}
            ref={node => { if (node) pins.current.set(building.building_id, node); else pins.current.delete(building.building_id) }}
            className={`map-pin ${selected === building.building_id ? 'active' : ''}`}
            aria-label={`地图标签 ${building.label}`} onClick={() => select(building.building_id, 'label')} hidden>
            <span className="pin-node"/>{building.label}</button>)}
        </div>
        {!ready && <div className="loading" role={error ? 'alert' : 'status'}>
          <Icon name={error ? 'info' : 'land'} size={28}/><span>{error || '正在载入地形与建筑模型'}</span></div>}
        {!photo && <div className="stage-bottom">
          <div className="layer-buttons" aria-label="地图图层">
            {LAYERS.filter(layer => !pilotView || !['public', 'details'].includes(layer.key)).map(layer => <button type="button" key={layer.key} aria-pressed={layers[layer.key]}
              onClick={() => setLayers(current => ({ ...current, [layer.key]: !current[layer.key] }))}>
              <i style={{ background: layer.color }}/>{layer.name}</button>)}
          </div>
          <div className="gesture-note">
            <span className="desktop-gestures"><Icon name="mouse" size={15}/> 拖动旋转 · 滚轮缩放 · 右键平移</span>
            <span className="touch-gestures"><Icon name="hand" size={15}/> 单指旋转 · 双指缩放和平移</span>
          </div>
        </div>}
        {sharedScene && <div className="map-attribution">
          <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a>
          {' · '}<a href="https://docs.overturemaps.org/attribution/" target="_blank" rel="noreferrer">Overture Maps</a>
          {' · '}<a href={DATA_URL + 'open-campus-data.zip'} download>开放地图数据</a>
        </div>}
      </section>
      <aside className="explorer" aria-label="建筑浏览">
        <div className="explorer-head">
          <div className="explorer-title"><span><Icon name="stack" size={18}/></span><h2>建筑导览</h2>
            <span className="entry-count">{data?.buildings.length ?? '—'} 栋</span></div>
          {data?.photo_views && <div className="photo-controls">
            <label htmlFor="photo-view">{sharedScene ? '实景参考视角' : '实景照片视角'}</label>
            <select id="photo-view" value={photo?.id ?? ''} disabled={!ready}
              onChange={event => showPhoto(event.currentTarget.value)}>
              <option value="">全校沙盘</option>
              {data.photo_views.map(view => <option key={view.id} value={view.id}>{view.id} · {view.title}</option>)}
            </select>
            {photo && <figure>
              {photo.thumbnail && <img src={photo.thumbnail} alt={photo.title + '原始参考照片'}/>}
              <figcaption>{photo.confidence}</figcaption>
            </figure>}
          </div>}
          <label className="search"><Icon name="search" size={17}/>
            <input type="search" placeholder="搜索建筑名称或 ID" aria-label="搜索建筑名称或 ID" value={query}
              onChange={event => setQuery(event.currentTarget.value)}
              onKeyDown={event => { if (event.key === 'Enter' && displayed[0]) navigate(displayed[0]) }}/>
          </label>
          {!pilotView && <div className="building-filter"><label htmlFor="parcel-select">地块</label>
            <select id="parcel-select" value={parcel} onChange={event => setParcel(Number(event.currentTarget.value))}>
              {parcels.map((name, index) => <option value={index} key={name}>{name}</option>)}
            </select>
            <span>{term || parcel ? `${matches.length} 个结果` : '重点建筑'}</span></div>}
        </div>
        <nav className="building-list" aria-label={pilotView ? '试点建筑' : '校园建筑'}>
          {displayed.map(building => <button type="button" key={building.building_id} data-building-id={building.building_id}
            aria-pressed={selected === building.building_id} className={selected === building.building_id ? 'chosen' : ''}
            onClick={() => navigate(building)}>
            <span className="list-icon"><Icon name={building.kind === '图书馆' ? 'library' : 'building'} size={17}/></span>
            <span className="list-label"><strong>{building.label}</strong><small>{building.name ? building.kind : building.building_id}</small></span>
            <Icon name="arrow" size={15}/>
          </button>)}
          {data && matches.length === 0 && <p className="no-results">没有匹配的建筑。</p>}
          {listed.length > displayed.length && <p className="no-results">显示前 {displayed.length} 个结果，可用名称或 ID 缩小范围。</p>}
        </nav>
        {active && photo?.scope !== 'reference' && <BuildingDetail building={active} originalName={original}
          focus={() => navigate(active)} edit={startRename}/>}
        <div className="explorer-footer"><Icon name="pin" size={13}/>
          {pilotView ? '试点范围' : '公开边界'} {data ? (data.area_m2 / 1e6).toFixed(2) : '—'} km²<span>GIS · Blender</span></div>
      </aside>
    </main>
    <dialog ref={nameEditor} aria-labelledby="rename-heading" className="data-dialog">
      <div className="dialog-top"><h2 id="rename-heading">修改建筑名称</h2>
        <button className="icon-button" type="button" aria-label="关闭改名" onClick={() => nameEditor.current?.close()}><Icon name="close"/></button></div>
      <form className="rename-form" onSubmit={event => { event.preventDefault(); saveName() }}>
        <label htmlFor="rename-building">名称</label>
        <input id="rename-building" value={editName} onChange={event => setEditName(event.currentTarget.value)} maxLength={80} required autoFocus/>
        <p>名称保存在当前浏览器，可随时恢复资料名称。</p>
        {nameError && <p role="alert">{nameError}</p>}
        <div>{original && <button type="button" onClick={() => saveName(true)}>恢复资料名称</button>}
          <button type="submit">保存名称</button></div>
      </form>
    </dialog>
    <dialog ref={info} aria-labelledby="data-heading" className="data-dialog">
      <div className="dialog-top"><h2 id="data-heading">数据说明</h2>
        <button type="button" className="icon-button" aria-label="关闭数据说明" onClick={() => info.current?.close()}><Icon name="close"/></button></div>
      {sharedScene && <p>校园数字沙盘为独立建模项目。地图数据按 ODbL 许可提供，校园开放和通行信息以学校发布为准。<a href={DATA_URL + 'data-notice.txt'}>查看地图数据来源与许可</a></p>}
      <p>{pilotView ? '试点沿用 OpenStreetMap 校园图层、第三阶段 Blender 模型及 SRTM 地形。' : '全校视图包含三个公开地块、669 栋有效建筑和既有道路、水系、绿地、广场及运动场。'}
        源经纬度使用 WGS84，局部米制坐标沿用既有 AEQD、ENU 基准。</p>
      {data?.display_extent_m2 && <p>校园边界外另加展示范围，使用存档 OpenStreetMap 的道路几何。南门、西南门和农林讲习所根据用户标注落位，照片相机按构图估算。</p>}
      {data?.flat_ground && <p>展示地面统一为 0 米，道路和水系使用分层绘制。建筑整体竖向平移，保留自身尺寸及原始坐标。</p>}
      {data?.vegetation_summary?.imagery_cluster && <p>绿化按 OpenStreetMap 林地、果园和树点布置，并用 10 米 Sentinel-2 影像补充高植被覆盖区。除 OSM 单株点外，树木位置、高度和冠幅为示意。</p>}
      <p>A 类为直接公布或地图记载，B 类为楼层推算，C 类为类型暂估。建筑详情标记了照片参考或按类型推演的外观细节。</p>
      {!pilotView && <p>树冠用于表达已映射植被范围，除原有 1 个 OSM 树点外，其他树木为景观示意。</p>}
      <p><a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noreferrer">© OpenStreetMap contributors</a>
        {' · '}<a href="https://docs.overturemaps.org/guides/buildings/" target="_blank" rel="noreferrer">Overture Maps 建筑数据</a></p>
    </dialog>
    <dialog ref={gateGallery} aria-labelledby="gate-heading" className="data-dialog gate-gallery">
      <div className="dialog-top"><h2 id="gate-heading">校门照片参考模型</h2>
        <button type="button" className="icon-button" aria-label="关闭校门参考" onClick={() => gateGallery.current?.close()}><Icon name="close"/></button></div>
      <p>{data?.places?.length ? '两栋校门可在全校沙盘中搜索定位。位置来自用户标注，朝向按道路推定。' :
        '两栋校门的外观已参考公开照片建模，地理落位和朝向待核实。'}</p>
      {data?.gate_references?.map(reference => <article key={reference.filename}>
        <h3>{reference.title}</h3><img src={reference.thumbnail} alt={reference.title + ' Blender 渲染图'}/>
        <p>{reference.description}</p><p><a href={reference.url} target="_blank" rel="noreferrer">照片资料</a>
          {' · '}<a href={reference.model} download={reference.filename}>下载 GLB</a></p>
      </article>)}
    </dialog>
  </>
}

createRoot(document.getElementById('root')!).render(<App/>)
