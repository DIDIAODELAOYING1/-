import * as THREE from 'three'
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js'
import { OrbitControls } from 'three/addons/controls/OrbitControls.js'
import { DATA_URL, type CampusData, type LayerVisibility, type MeshData, type PhotoView, type XYZ } from './data'
import { gradeSports, groundLevels, originalGround } from './grade'

const boardPalette: Record<string, number> = {
  ground: 0xcbd1a9, green: 0x91a975, sports: 0xa5ad69,
  public: 0xd4cbb6, roads: 0x9b9b91, paths: 0xc4bda9,
  banks: 0x9db4a0, water: 0x6f9eab, side: 0xd0c9ac, lip: 0xa9a083, courts: 0xf4ead0,
  context_ground: 0xbbc1a9, context_roads: 0xa7a79f, context_paths: 0xc4bdab,
}

const modelColors = { wall: 0xe4e1d3, roof: 0xf1eee4, base: 0xbab3a2 }
const campusWallColors: Record<string, number> = {
  university: 0xe8e1d2, dormitory: 0xddc7b2, residential: 0xddd4c5,
  hospital: 0xdce2de, library: 0xddd6c7, hall: 0xe1c6ae,
}
const accent = new THREE.Color(0x52826a)
const facadePalette: Record<string, number> = {
  window_cool: 0x7f9c98, window_warm: 0x8d877d, entry: 0x52625a, cornice: 0xf0ebe0, sill: 0xbcb7a5,
}

const surface = (color: number, flatShading = false) =>
  new THREE.MeshStandardMaterial({ color, flatShading, roughness: 0.91 })

function makeMesh(data: MeshData, material: THREE.Material) {
  const geometry = new THREE.BufferGeometry()
  geometry.setAttribute('position', new THREE.Float32BufferAttribute(data.positions, 3))
  geometry.setIndex(data.indices)
  geometry.computeVertexNormals()
  const mesh = new THREE.Mesh(geometry, material)
  mesh.receiveShadow = true
  return mesh
}

function treeInstances(data: CampusData) {
  const stack = new THREE.Group()
  const stem = new THREE.InstancedMesh(new THREE.CylinderGeometry(.63, .86, 1, 5),
    surface(0x75684f, true), data.trees.length)
  const canopy = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(1, 0),
    surface(0xffffff, true), data.trees.length)
  const crown = new THREE.InstancedMesh(new THREE.IcosahedronGeometry(1, 0),
    surface(0xffffff, true), data.trees.length)
  const dummy = new THREE.Object3D()
  const flowers = {
    gold: [new THREE.Color(0xe4ad39), new THREE.Color(0xf3d765)],
    pink: [new THREE.Color(0xc680a4), new THREE.Color(0xe5bed0)],
  }
  const leafColors = [new THREE.Color(0x5f8558), new THREE.Color(0x789862)]
  const foliage = {
    woodland: [new THREE.Color(0x3d654b), new THREE.Color(0x648651)],
    orchard: [new THREE.Color(0x637c42), new THREE.Color(0x899859)],
    broadleaf: [new THREE.Color(0x547b51), new THREE.Color(0x819c63)],
  }
  const leafColor = new THREE.Color()
  data.trees.forEach((record, index) => {
    const [x, y, z] = record.position
    const h = record.height
    const crownRadius = record.crown_m ?? h * .43
    const modeled = record.crown_m !== undefined
    dummy.rotation.set(0, index * 0.73, 0)
    const grade = data.flat_ground ? .035 : y
    dummy.position.set(x, grade + h * .2, z)
    const trunkWidth = modeled ? Math.min(1.12, h * .09) : 1.8
    dummy.scale.set(trunkWidth, h * .42, trunkWidth)
    dummy.updateMatrix()
    stem.setMatrixAt(index, dummy.matrix)
    dummy.position.set(x, grade + h * .63, z)
    dummy.scale.set(crownRadius, h * (modeled ? .30 : .44), crownRadius * .93)
    dummy.updateMatrix()
    canopy.setMatrixAt(index, dummy.matrix)
    const pair = record.species ? flowers[record.species] : record.form ? foliage[record.form] : leafColors
    const tone = record.tone ?? 0
    canopy.setColorAt(index, leafColor.copy(pair[0]).lerp(pair[1], tone * .48))
    dummy.position.set(x - (modeled ? crownRadius * .17 : .35), grade + h * (modeled ? .79 : .87), z)
    dummy.scale.set(crownRadius * .78, h * (modeled ? .235 : .35), crownRadius * .74)
    dummy.updateMatrix()
    crown.setMatrixAt(index, dummy.matrix)
    crown.setColorAt(index, leafColor.copy(pair[1]).lerp(pair[0], tone * .45))
  })
  for (const mesh of [stem, canopy, crown]) {
    mesh.castShadow = mesh.receiveShadow = true
    stack.add(mesh)
  }
  return stack
}

function facadeInstances(records: Record<string, number[]>, owners?: Record<string, string[]>, shifts?: Map<string, number>) {
  const group = new THREE.Group()
  const slab = new THREE.BoxGeometry(1, 1, 1)
  const plane = new THREE.PlaneGeometry(1, 1)
  const transform = new THREE.Object3D()
  for (const [key, values] of Object.entries(records)) {
    const mesh = new THREE.InstancedMesh(key === 'cornice' || key === 'entry' ? slab : plane,
      surface(facadePalette[key]), values.length / 7)
    for (let i = 0; i < values.length; i += 7) {
      const shift = shifts?.get(owners?.[key]?.[i / 7] ?? '') ?? 0
      transform.position.set(values[i], values[i+1] + shift, values[i+2])
      transform.scale.set(values[i+3], values[i+4], values[i+5])
      transform.rotation.set(0, values[i+6], 0)
      transform.updateMatrix()
      mesh.setMatrixAt(i / 7, transform.matrix)
    }
    mesh.receiveShadow = true
    group.add(mesh)
  }
  return group
}

export async function createCampusScene(
  host: HTMLDivElement,
  data: CampusData,
  labels: Map<string, HTMLButtonElement>,
  onSelect: (id: string) => void,
) {
  const scene = new THREE.Scene()
  const campusWorld = new THREE.Group()
  scene.add(campusWorld)
  const full = data.mode === 'full'
  const flat = Boolean(data.flat_ground)
  const campusGrade = flat ? originalGround(data.layers.ground) : undefined
  const contextGrade = flat ? originalGround(data.layers.context_ground) : undefined
  const sampleGrade = (x: number, z: number) => campusGrade?.(x, z) ?? contextGrade?.(x, z)
  const buildingShifts = new Map<string, number>()
  const priorBounds = new Map<string, { base: number; height: number }>()
  let sportsOutsideTerrain = 0
  const span = Math.max(data.width, data.depth)
  const renderer = new THREE.WebGLRenderer({ alpha: true, antialias: true, powerPreference: 'high-performance' })
  renderer.setPixelRatio(Math.min(devicePixelRatio, matchMedia('(max-width: 750px)').matches ? 1.4 : 1.75))
  renderer.setClearColor(0x000000, 0)
  renderer.toneMapping = THREE.ACESFilmicToneMapping
  renderer.toneMappingExposure = 1.2
  renderer.shadowMap.enabled = true
  renderer.shadowMap.type = THREE.PCFSoftShadowMap
  renderer.shadowMap.autoUpdate = false
  const canvas = renderer.domElement
  canvas.setAttribute('aria-label', '可旋转、缩放和平移的五山校园三维场景')
  canvas.tabIndex = 0
  host.append(canvas)

  const camera = new THREE.PerspectiveCamera(38, 1, 7, Math.max(4400, span * 4))
  const controls = new OrbitControls(camera, canvas)
  controls.enableDamping = true
  controls.dampingFactor = .13
  controls.minDistance = 56
  controls.maxDistance = Math.max(2750, span * 2.8)
  controls.maxPolarAngle = Math.PI * .49
  controls.zoomToCursor = false
  controls.touches.ONE = THREE.TOUCH.ROTATE
  controls.touches.TWO = THREE.TOUCH.DOLLY_PAN
  controls.listenToKeyEvents(canvas)

  scene.add(new THREE.HemisphereLight(0xfffff2, 0x9b9c7f, 2.15))
  const key = new THREE.DirectionalLight(0xfff4de, 2.0)
  key.position.set(-330, 550, -305).multiplyScalar(full ? 3.2 : 1)
  key.castShadow = true
  const shadowSide = Math.max(data.width, data.depth) * .68
  key.shadow.camera.left = key.shadow.camera.bottom = -shadowSide
  key.shadow.camera.right = key.shadow.camera.top = shadowSide
  key.shadow.camera.far = Math.max(1400, span * 1.3)
  key.shadow.mapSize.set(full ? 2048 : 1536, full ? 2048 : 1536)
  key.shadow.normalBias = full ? 1.25 : .22
  key.shadow.bias = full ? -.00068 : -.0002
  scene.add(key)
  const shadowBase = new THREE.Mesh(new THREE.PlaneGeometry(Math.max(2900, span * 2), Math.max(2900, span * 2)),
    new THREE.ShadowMaterial({ opacity: .15, depthWrite: false }))
  shadowBase.position.y = flat ? -.2 : data.bottom - .2
  shadowBase.rotation.x = -Math.PI / 2
  shadowBase.receiveShadow = true
  campusWorld.add(shadowBase)

  const layerObjects = new Map<string, THREE.Object3D>()
  for (const [name, layer] of Object.entries(data.layers)) {
    if (flat && !(name in groundLevels)) continue
    const material = surface(boardPalette[name], name === 'side' || name === 'lip')
    if (name === 'side' || name === 'lip') material.side = THREE.DoubleSide
    const surfaceData = flat ? { ...layer, positions: layer.positions.map((value, index) => index % 3 === 1 ? groundLevels[name] : value) } : layer
    const model = makeMesh(surfaceData, material)
    model.name = name
    campusWorld.add(model)
    layerObjects.set(name, model)
  }
  const treeLayer = treeInstances(data)
  campusWorld.add(treeLayer)
  layerObjects.set('trees', treeLayer)
  const borderMaterial = new THREE.LineBasicMaterial({ color: 0x8d947e, transparent: true, opacity: .57 })
  for (const ring of data.boundary) {
    const geometry = new THREE.BufferGeometry().setFromPoints(ring.map(([x, y, z]) => new THREE.Vector3(x, flat ? .145 : y, z)))
    campusWorld.add(new THREE.Line(geometry, borderMaterial))
  }

  const roots = new Map<string, THREE.Object3D>()
  const files = new Map<string, string>()
  const paint = new Map<string, { material: THREE.MeshStandardMaterial; original: THREE.Color }[]>()
  const items = [...data.buildings, ...(data.places ?? [])]
  const lookup = new Map(items.map(building => [building.building_id, building]))
  const loader = new GLTFLoader()
  const supplements = new Map<string, THREE.Group>()
  try {
    const assetPaths = new Set(items.map(building => building.asset).filter((asset): asset is string => Boolean(asset)))
    items.forEach(building => { if (building.replacement) assetPaths.add(building.replacement) })
    const objects = new Map<string, Map<string, THREE.Object3D>>()
    await Promise.all([...assetPaths].map(async asset => {
      const gltf = await loader.loadAsync(DATA_URL + asset)
      const entries = new Map<string, THREE.Object3D>()
      gltf.scene.traverse(node => {
        const id = node.userData.building_id
        if (typeof id !== 'string') return
        if (entries.has(id)) throw new Error(`GLB 建筑 ID 重复 · ${id}`)
        entries.set(id, node)
      })
      objects.set(asset, entries)
    }))
    for (const bundle of data.bundles ?? []) {
      if (objects.get(bundle.url)?.size !== bundle.count) throw new Error(`GLB 分区 ID 数量异常 · ${bundle.partition}`)
    }
    const georeferenced = new THREE.Group()
    georeferenced.position.set(-data.offset[0], -data.offset[1], -data.offset[2])
    campusWorld.add(georeferenced)
    await Promise.all(items.map(async building => {
      const id = building.building_id
      let group: THREE.Object3D = new THREE.Group()
      const asset = building.replacement || building.asset
      if (asset) {
        if (building.asset && !objects.get(building.asset)?.has(id)) throw new Error(`GLB 分区缺失建筑 · ${id}`)
        const node = objects.get(asset)?.get(id)
        if (!node) throw new Error(`GLB 建筑 ID 不匹配 · ${id}`)
        group = node
        georeferenced.add(group)
        files.set(id, asset)
      } else {
        if (!building.meshes) throw new Error(`建筑体块缺失 · ${id}`)
        const elements = Object.entries(building.meshes) as [keyof typeof modelColors, MeshData][]
        for (const [part, mesh] of elements) {
          group.add(makeMesh(mesh, surface(modelColors[part], part === 'wall')))
        }
      }
      group.name = building.name || id
      group.visible = building.place_type !== 'underground'
      const materials: { material: THREE.MeshStandardMaterial; original: THREE.Color }[] = []
      group.traverse(node => {
        if (!(node instanceof THREE.Mesh)) return
        node.userData.buildingId = id
        node.castShadow = building.place_type !== 'sport'
        node.receiveShadow = true
        const register = (material: THREE.Material) => {
          if (!(material instanceof THREE.MeshStandardMaterial)) return material
          const unique: THREE.MeshStandardMaterial = asset ? material.clone() : material
          const wall = full && building.category ? campusWallColors[building.category] ?? modelColors.wall : modelColors.wall
          if (asset && !material.name.startsWith('SCAU detail')) unique.color.set(material.name.includes('reference tile') ? 0x627e68 :
            material.name.startsWith('Roof') ? modelColors.roof : material.name.startsWith('Base') ? modelColors.base : wall)
          materials.push({ material: unique, original: unique.color.clone() })
          return unique
        }
        node.material = Array.isArray(node.material) ? node.material.map(register) : register(node.material)
      })
      roots.set(id, group)
      paint.set(id, materials)
      if (!asset) campusWorld.add(group)
      if (flat && building.place_type !== 'underground') {
        group.updateWorldMatrix(true, true)
        const old = new THREE.Box3().setFromObject(group)
        priorBounds.set(id, { base: old.min.y, height: old.max.y - old.min.y })
        let shift = -old.min.y
        if (building.place_type === 'sport') {
          sportsOutsideTerrain += gradeSports(group, sampleGrade, 1.12)
          shift = .2 - building.roof_point[1]
        } else group.position.y += shift
        buildingShifts.set(id, shift)
        const moved = (point: XYZ): XYZ => [point[0], point[1] + shift, point[2]]
        lookup.set(id, { ...building, roof_point: moved(building.roof_point), label_point: moved(building.label_point) })
      }
    }))
    if (data.details) {
      const details = facadeInstances(data.details, data.detail_owners, buildingShifts)
      layerObjects.set('details', details)
      campusWorld.add(details)
    }
    await Promise.all((data.scene_models ?? []).map(async model => {
      const { scene: group } = await loader.loadAsync(DATA_URL + model.asset)
      group.name = model.key
      group.visible = !model.isolated
      group.traverse(node => {
        if (node instanceof THREE.Mesh) {
          node.castShadow = !model.layer
          node.receiveShadow = true
        }
      })
      supplements.set(model.key, group)
      if (model.isolated) scene.add(group)
      else {
        georeferenced.add(group)
        if (flat && model.layer === 'sports') sportsOutsideTerrain += gradeSports(group, sampleGrade, 1.01)
        layerObjects.set(model.layer === 'sports' ? 'fieldDetail' : model.key, group)
      }
    }))
  } catch (error) {
    controls.dispose()
    disposeScene(scene)
    renderer.dispose()
    canvas.remove()
    throw error
  }

  let dirty = true
  let selected = ''
  let size = { width: 1, height: 1 }
  let photo: PhotoView | undefined
  const projected = new THREE.Vector3()
  const ray = new THREE.Raycaster()
  const north = new THREE.Vector3(0, 0, -1)
  const probe = new THREE.Vector3()
  const visible = ['ground', 'roads', 'paths', 'green', 'trees', 'sports', 'courts', 'public', 'water', 'banks',
    'details', 'context_ground', 'context_roads', 'context_paths', 'fieldDetail']
  const initialPolar = Math.PI / 4
  const initialAzimuth = Math.PI / 4

  function positionLabels() {
    const occupied: [number, number][] = []
    const ordered = [...labels].sort(([a], [b]) => Number(b === selected) - Number(a === selected))
    for (const [id, element] of ordered) {
      const building = lookup.get(id)
      if (!building) continue
      projected.set(...building.label_point).project(camera)
      const x = (1 + projected.x) * .5 * size.width
      const y = (1 - projected.y) * .5 * size.height
      const collision = full && occupied.some(([a, b]) => Math.abs(a - x) < 106 && Math.abs(b - y) < 36)
      const show = roots.get(id)?.visible && !photo && !collision && projected.z > -1 && projected.z < 1 &&
        x > 50 && x < size.width - 50 && y > 105 && y < size.height - 50
      element.style.left = `${x}px`
      element.style.top = `${y}px`
      element.hidden = !show
      if (show) occupied.push([x, y])
    }
    camera.getWorldDirection(probe)
    const yaw = Math.atan2(probe.x, -probe.z)
    host.parentElement?.style.setProperty('--view-heading', `${-yaw}rad`)
  }

  function photoFrame() {
    if (!photo) return { x: 0, y: 0, ...size }
    const width = Math.floor(Math.min(size.width, size.height * photo.aspect))
    const height = Math.floor(width / photo.aspect)
    return { x: Math.floor((size.width - width) / 2), y: Math.floor((size.height - height) / 2), width, height }
  }

  function setScope(view?: PhotoView) {
    photo = view
    const isolated = view?.scope === 'reference'
    campusWorld.visible = !isolated
    for (const spec of data.scene_models ?? []) {
      if (spec.isolated) supplements.get(spec.key)!.visible = isolated && view?.key === spec.key
    }
    camera.fov = view?.fov ?? 38
    const frame = photoFrame()
    camera.aspect = frame.width / Math.max(1, frame.height)
    camera.updateProjectionMatrix()
    controls.minDistance = view ? 2 : 56
    controls.maxPolarAngle = view ? Math.PI * .72 : Math.PI * .49
    renderer.shadowMap.needsUpdate = true
  }

  function goToPhoto(view: PhotoView) {
    setScope(view)
    controls.enableDamping = false
    controls.update()
    camera.position.set(...view.eye)
    controls.target.set(...view.target)
    const shift = view.scope === 'campus' ? buildingShifts.get(view.building_id) ?? 0 : 0
    camera.position.y += shift
    controls.target.y += shift
    controls.update()
    controls.enableDamping = true
    dirty = true
  }

  function reset(top = false) {
    setScope()
    const aspect = camera.aspect
    const angle = THREE.MathUtils.degToRad(camera.fov / 2)
    const projectedWidth = (data.width + data.depth) * .36
    const margin = size.width > 750 ? 1.19 : 1.10
    const distance = Math.max(projectedWidth / (Math.tan(angle) * aspect), 350 / Math.tan(angle)) * margin
    controls.target.set(0, 3, 0)
    camera.position.copy(controls.target).add(new THREE.Vector3().setFromSphericalCoords(
      distance, top ? .06 : initialPolar, top ? 0 : initialAzimuth))
    controls.update()
    dirty = true
  }

  function resize() {
    const { width, height } = host.getBoundingClientRect()
    if (width < 1 || height < 1) return
    const first = size.width === 1
    size = { width, height }
    const frame = photoFrame()
    camera.aspect = frame.width / Math.max(1, frame.height)
    camera.updateProjectionMatrix()
    renderer.setSize(width, height, false)
    if (first) reset()
    dirty = true
  }

  const resizeObserver = new ResizeObserver(resize)
  resizeObserver.observe(host)
  resize()
  controls.addEventListener('change', () => { dirty = true })
  renderer.shadowMap.needsUpdate = true
  renderer.setAnimationLoop(() => {
    controls.update()
    if (!dirty) return
    if (full) {
      const near = photo ? .1 : Math.max(5, camera.position.distanceTo(controls.target) / 180)
      if (Math.abs(camera.near - near) > .01) {
        camera.near = near
        camera.updateProjectionMatrix()
      }
    }
    renderer.setScissorTest(false)
    renderer.setViewport(0, 0, size.width, size.height)
    renderer.clear()
    const frame = photoFrame()
    if (photo) {
      renderer.setViewport(frame.x, frame.y, frame.width, frame.height)
      renderer.setScissor(frame.x, frame.y, frame.width, frame.height)
      renderer.setScissorTest(true)
    }
    renderer.render(scene, camera)
    positionLabels()
    dirty = false
  })

  const pointers = new Set<number>()
  let pointerStart: { x: number; y: number } | undefined
  let multiTouch = false
  function pointerDown(event: PointerEvent) {
    if (event.button !== 0) return
    pointers.add(event.pointerId)
    if (pointers.size === 1) {
      pointerStart = { x: event.clientX, y: event.clientY }
      multiTouch = false
    } else multiTouch = true
  }
  function pointerUp(event: PointerEvent) {
    if (!pointers.delete(event.pointerId) || multiTouch || !pointerStart) return
    if (photo?.scope === 'reference') return
    if (Math.hypot(event.clientX - pointerStart.x, event.clientY - pointerStart.y) > 6) return
    const rect = canvas.getBoundingClientRect()
    const frame = photoFrame()
    const cursor = new THREE.Vector2((event.clientX - rect.left - frame.x) / frame.width * 2 - 1,
      1 - (event.clientY - rect.top - frame.y) / frame.height * 2)
    if (Math.abs(cursor.x) > 1 || Math.abs(cursor.y) > 1) return
    ray.setFromCamera(cursor, camera)
    const hit = ray.intersectObjects([...roots.values()].filter(root => root.visible), true)[0]
    if (hit?.object.userData.buildingId) onSelect(hit.object.userData.buildingId as string)
  }
  const pointerCancel = (event: PointerEvent) => { pointers.delete(event.pointerId) }
  const onContextMenu = (event: Event) => event.preventDefault()
  canvas.addEventListener('pointerdown', pointerDown)
  canvas.addEventListener('pointerup', pointerUp)
  canvas.addEventListener('pointercancel', pointerCancel)
  canvas.addEventListener('contextmenu', onContextMenu)

  const setSelected = (id: string) => {
    for (const saved of paint.get(selected) ?? []) saved.material.color.copy(saved.original)
    selected = id
    for (const saved of paint.get(selected) ?? []) {
      const preserveMaterial = saved.material.name.startsWith('SCAU detail')
      saved.material.color.copy(saved.original).lerp(accent, preserveMaterial ? .23 : .83)
    }
    dirty = true
  }
  const setLayers = (layers: LayerVisibility) => {
    const flags = { roads: layers.roads, paths: layers.roads, context_roads: layers.roads, context_paths: layers.roads,
      green: layers.green, trees: layers.green, sports: layers.sports, fieldDetail: layers.sports,
      courts: layers.sports, banks: layers.water, water: layers.water, public: layers.public, details: layers.details }
    Object.entries(flags).forEach(([name, show]) => { const layer = layerObjects.get(name); if (layer) layer.visible = show })
    for (const place of data.places ?? []) {
      if (place.place_type === 'sport') roots.get(place.building_id)!.visible = layers.sports
    }
    renderer.shadowMap.needsUpdate = true
    dirty = true
  }
  const zoom = (factor: number) => {
    const offset = camera.position.clone().sub(controls.target)
    const distance = THREE.MathUtils.clamp(offset.length() * factor, controls.minDistance, controls.maxDistance)
    camera.position.copy(controls.target).add(offset.setLength(distance))
    controls.update()
    dirty = true
  }
  const focus = (id: string) => {
    const building = lookup.get(id)
    if (!building) return
    if (photo) reset()
    const offset = camera.position.clone().sub(controls.target).normalize()
    controls.target.set(...building.roof_point)
    const radius = Math.sqrt(building.footprint_area_m2)
    const minimum = building.place_type === 'landmark' ? 59 : 135
    camera.position.copy(controls.target).add(offset.setLength(Math.max(minimum, radius * (size.width < 600 ? 3.7 : 2.6))))
    controls.update()
    dirty = true
  }

  function inspect() {
    scene.updateMatrixWorld(true)
    const geographic = data.buildings.map(building => {
      const node = roots.get(building.building_id)!
      const expected = new THREE.Vector3(...lookup.get(building.building_id)!.roof_point)
      const vertical = new THREE.Raycaster(expected.clone().add(new THREE.Vector3(0, 120, 0)), new THREE.Vector3(0, -1, 0))
      const hit = vertical.intersectObject(node, true)[0]
      const box = new THREE.Box3().setFromObject(node)
      const material = paint.get(building.building_id)?.[0]
      return { id: building.building_id, asset: files.get(building.building_id) ?? null,
        roof_delta_m: hit ? hit.point.y - expected.y : null, expected_world_xyz: expected.toArray(),
        actual_roof_xyz: hit?.point.toArray() ?? null, vertical_extent_m: box.max.y - box.min.y,
        base_y: box.min.y, original_base_y: priorBounds.get(building.building_id)?.base,
        original_extent_m: priorBounds.get(building.building_id)?.height,
        highlighted: Boolean(material && !material.material.color.equals(material.original)) }
    })
    const places = (data.places ?? []).map(place => {
      const root = roots.get(place.building_id)!
      const box = new THREE.Box3().setFromObject(root)
      return { id: place.building_id, asset: files.get(place.building_id), visible: root.visible,
        bounds: [box.min.toArray(), box.max.toArray()], focus: lookup.get(place.building_id)!.roof_point }
    })
    return { engine: `Three.js r${THREE.REVISION}`,
      glb: Object.fromEntries([...files].filter(([id]) => !id.startsWith('landmark:'))), buildings: geographic, places,
      underground: data.buildings.filter(b => b.place_type === 'underground').every(b => !roots.get(b.building_id)?.visible),
      selected, photo: photo ? { id: photo.id, scope: photo.scope, frame: photoFrame() } : null,
      additional_assets: Object.fromEntries((data.scene_models ?? []).map(m => [m.asset, supplements.get(m.key)?.visible])),
      view: { yaw: controls.getAzimuthalAngle(), polar: controls.getPolarAngle(),
        range: camera.position.distanceTo(controls.target), target: controls.target.toArray(), eye: camera.position.toArray(), fov: camera.fov },
      render: { calls: renderer.info.render.calls, triangles: renderer.info.render.triangles, width: canvas.width, height: canvas.height },
      tree_instances: treeLayer.children[0] instanceof THREE.InstancedMesh ? treeLayer.children[0].count : 0,
      grade: flat ? { elevations: Object.fromEntries(Object.entries(groundLevels).filter(([name]) => layerObjects.has(name))),
        sports_unmatched_vertices: sportsOutsideTerrain } : null,
      compass_reference: north.toArray(), visible_layers: Object.fromEntries(visible.map(layer => [layer, layerObjects.get(layer)?.visible])) }
  }

  function screenPoint(id: string) {
    const building = lookup.get(id)
    if (!building) return null
    const position = new THREE.Vector3(...building.roof_point).project(camera)
    const rect = canvas.getBoundingClientRect()
    const frame = photoFrame()
    return { x: rect.left + frame.x + ((position.x + 1) / 2) * frame.width,
      y: rect.top + frame.y + ((1 - position.y) / 2) * frame.height }
  }

  return {
    reset, zoom, focus, setSelected, setLayers, goToPhoto, inspect, screenPoint,
    refreshLabels() { dirty = true },
    dispose() {
      renderer.setAnimationLoop(null)
      resizeObserver.disconnect()
      controls.dispose()
      canvas.removeEventListener('pointerdown', pointerDown)
      canvas.removeEventListener('pointerup', pointerUp)
      canvas.removeEventListener('pointercancel', pointerCancel)
      canvas.removeEventListener('contextmenu', onContextMenu)
      disposeScene(scene)
      renderer.shadowMap.enabled = false
      renderer.dispose()
      canvas.remove()
    },
  }
}

function disposeScene(scene: THREE.Scene) {
  const materials = new Set<THREE.Material>()
  scene.traverse(node => {
    if (!(node instanceof THREE.Mesh || node instanceof THREE.Line)) return
    node.geometry.dispose()
    if (Array.isArray(node.material)) node.material.forEach(item => materials.add(item))
    else materials.add(node.material)
  })
  materials.forEach(item => item.dispose())
}
