import * as THREE from 'three'
import type { MeshData } from './data'

export const groundLevels: Record<string, number> = {
  ground: 0, context_ground: 0, banks: .021, green: .032, water: .045,
  sports: .054, public: .064, context_paths: .077, paths: .085,
  context_roads: .096, roads: .106, courts: .12,
}

/** Index the original terrain in 40 m cells for regrading draped sports surfaces. */
export function originalGround(mesh: MeshData | undefined) {
  const positions = mesh?.positions ?? []
  const indices = mesh?.indices ?? []
  const cells = new Map<string, number[]>()
  const cell = (value: number) => Math.floor(value / 40)
  for (let i = 0; i < indices.length; i += 3) {
    const [a, b, c] = indices.slice(i, i + 3).map(index => index * 3)
    const east = [positions[a], positions[b], positions[c]]
    const south = [positions[a + 2], positions[b + 2], positions[c + 2]]
    for (let x = cell(Math.min(...east)); x <= cell(Math.max(...east)); x++) {
      for (let z = cell(Math.min(...south)); z <= cell(Math.max(...south)); z++) {
        const key = `${x},${z}`
        const faces = cells.get(key)
        if (faces) faces.push(i)
        else cells.set(key, [i])
      }
    }
  }
  return (x: number, z: number) => {
    for (const i of cells.get(`${cell(x)},${cell(z)}`) ?? []) {
      const a = indices[i] * 3, b = indices[i + 1] * 3, c = indices[i + 2] * 3
      const ax = positions[a], az = positions[a + 2]
      const bx = positions[b] - ax, bz = positions[b + 2] - az
      const cx = positions[c] - ax, cz = positions[c + 2] - az
      const det = bx * cz - bz * cx
      if (Math.abs(det) < 1e-9) continue
      const u = ((x - ax) * cz - (z - az) * cx) / det
      const v = (bx * (z - az) - bz * (x - ax)) / det
      if (u >= -1e-5 && v >= -1e-5 && u + v <= 1.00001) {
        return (1 - u - v) * positions[a + 1] + u * positions[b + 1] + v * positions[c + 1]
      }
    }
    return undefined
  }
}

export function gradeSports(root: THREE.Object3D, sample: ReturnType<typeof originalGround>, oldLift: number) {
  root.updateWorldMatrix(true, true)
  const point = new THREE.Vector3(), inverse = new THREE.Matrix4()
  let unmatched = 0
  root.traverse(node => {
    if (!(node instanceof THREE.Mesh)) return
    node.geometry = node.geometry.clone()
    const geometry = node.geometry as THREE.BufferGeometry
    const positions = geometry.getAttribute('position')
    inverse.copy(node.matrixWorld).invert()
    for (let i = 0; i < positions.count; i++) {
      point.fromBufferAttribute(positions, i).applyMatrix4(node.matrixWorld)
      const prior = sample(point.x, point.z)
      if (prior === undefined) {
        unmatched++
        continue
      }
      point.y = Math.max(.135, point.y - prior - oldLift + .16)
      point.applyMatrix4(inverse)
      positions.setXYZ(i, point.x, point.y, point.z)
    }
    positions.needsUpdate = true
    geometry.computeVertexNormals()
    geometry.computeBoundingBox()
    geometry.computeBoundingSphere()
  })
  return unmatched
}
