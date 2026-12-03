export type XYZ = [number, number, number]

export interface MeshData {
  positions: number[]
  indices: number[]
}

export interface Building {
  building_id: string
  name: string
  label: string
  kind: string
  coordinates: [number, number]
  height_m: number
  height_class: 'A' | 'B' | 'C' | 'D'
  height_confidence: string
  height_source: string
  floors: number | null
  dataset: string
  source_url: string
  footprint_area_m2: number
  roof_point: XYZ
  label_point: XYZ
  asset: string | null
  asset_sha256?: string
  photo_reference?: string
  height_reference_url?: string
  meshes?: Record<'wall' | 'roof' | 'base', MeshData>
  partition?: string
  parcel?: number
  featured?: boolean
  category?: string
  aliases?: string[]
  replacement?: string
  appearance_reference_url?: string
  facade_rows?: number
  facade_source?: string
  photo_note?: string
  place_type?: 'landmark' | 'sport' | 'underground'
  name_confidence?: string
  name_source?: string
  evidence?: { title: string; url: string; published: string | null; captured: string | null; view: string }[]
  lod?: 'LOD1' | 'LOD2' | 'LOD3'
}

export interface PhotoView {
  id: string
  title: string
  key: string
  building_id: string
  scope: 'campus' | 'reference'
  eye: XYZ
  target: XYZ
  fov: number
  aspect: number
  confidence: string
  thumbnail?: string
}

export interface CampusData {
  buildings: Building[]
  layers: Record<string, MeshData>
  boundary: XYZ[][]
  trees: {
    position: XYZ; height: number; source_id: string; species?: 'gold' | 'pink'
    crown_m?: number; form?: 'woodland' | 'orchard' | 'broadleaf'; tone?: number
  }[]
  counts: Record<string, number>
  area_m2: number
  bottom: number
  width: number
  depth: number
  offset: XYZ
  water_names: number
  mode?: 'full'
  places?: Building[]
  bundles?: { url: string; sha256: string; count: number; partition: string }[]
  details?: Record<string, number[]>
  detail_owners?: Record<string, string[]>
  flat_ground?: boolean
  gate_references?: { title: string; description: string; url: string; thumbnail: string; model: string; filename: string }[]
  vegetation_summary?: Record<string, number>
  display_extent_m2?: number
  photo_views?: PhotoView[]
  scene_models?: { key: string; asset: string; isolated?: boolean; layer?: 'sports' }[]
}

export const DATA_URL = import.meta.env.BASE_URL + 'data/'
export const PUBLIC_SITE = import.meta.env.MODE === 'public-deploy'

export async function loadCampus(name: string, signal: AbortSignal): Promise<{ data: CampusData; shared: boolean }> {
  if (!PUBLIC_SITE) {
    const local = await fetch(DATA_URL + name, { signal })
    if (local.ok && local.headers.get('content-type')?.includes('application/json')) {
      return { data: await local.json() as CampusData, shared: false }
    }
    if (!local.ok && local.status !== 404) throw new Error(`校园数据载入失败 · HTTP ${local.status}`)
  }
  const response = await fetch(DATA_URL + name + '.gz', { signal })
  if (!response.ok) throw new Error(`校园数据载入失败 · HTTP ${response.status}`)
  const body = await response.arrayBuffer()
  const magic = new Uint8Array(body, 0, Math.min(2, body.byteLength))
  const json = magic[0] === 0x1f && magic[1] === 0x8b
    ? new Response(new Blob([body]).stream().pipeThrough(new DecompressionStream('gzip')))
    : new Response(body)
  return { data: await json.json() as CampusData, shared: true }
}

export const LAYERS = [
  { key: 'roads', name: '道路', color: '#a09e94' },
  { key: 'green', name: '绿地', color: '#779261' },
  { key: 'water', name: '水系', color: '#78aab4' },
  { key: 'sports', name: '运动场', color: '#a5af6a' },
  { key: 'public', name: '广场', color: '#b9af9a' },
  { key: 'details', name: '立面细节', color: '#888f82' },
] as const

export type LayerKey = typeof LAYERS[number]['key']
export type LayerVisibility = Record<LayerKey, boolean>
