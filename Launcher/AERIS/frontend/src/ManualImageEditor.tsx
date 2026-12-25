import { useEffect, useRef, useState, type PointerEvent } from 'react'
import './ManualImageEditor.css'

const API = import.meta.env.VITE_AERIS_API_URL ?? 'http://127.0.0.1:8001'
type Point = { x: number; y: number }
type Stroke = { points: Point[]; size: number; erase: boolean; color: string }
type Crop = { x: number; y: number; width: number; height: number }
type Props = {
  src: string
  title: string
  onClose: () => void
  onSaved: (image: { id: string; url: string; filename: string }) => void
}

export default function ManualImageEditor({ src, title, onClose, onSaved }: Props) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const overlayRef = useRef<HTMLCanvasElement>(null)
  const imageRef = useRef<HTMLImageElement | null>(null)
  const originalImageRef = useRef<HTMLImageElement | null>(null)
  const baseSnapshotRef = useRef<HTMLCanvasElement | null>(null)
  const activeStroke = useRef<Stroke | null>(null)
  const cropStart = useRef<Point | null>(null)
  const [mode, setMode] = useState<'crop' | 'brush' | 'eraser'>('crop')
  const [brightness, setBrightness] = useState(100)
  const [contrast, setContrast] = useState(100)
  const [saturation, setSaturation] = useState(100)
  const [brushSize, setBrushSize] = useState(24)
  const [brushColor, setBrushColor] = useState('#ffffff')
  const [strokes, setStrokes] = useState<Stroke[]>([])
  const [redo, setRedo] = useState<Stroke[]>([])
  const [crop, setCrop] = useState<Crop | null>(null)
  const [saving, setSaving] = useState(false)
  const [transforming, setTransforming] = useState(false)
  const [transformNote, setTransformNote] = useState('')
  const [resizeEnabled, setResizeEnabled] = useState(false)
  const [outputWidth, setOutputWidth] = useState(1024)
  const [outputHeight, setOutputHeight] = useState(1024)
  const [error, setError] = useState('')

  useEffect(() => {
    let alive = true
    const image = new Image()
    image.crossOrigin = 'anonymous'
    image.onload = () => {
      if (!alive) return
      imageRef.current = image
      originalImageRef.current = image
      setOutputWidth(image.naturalWidth)
      setOutputHeight(image.naturalHeight)
      const canvas = canvasRef.current
      const overlay = overlayRef.current
      if (!canvas || !overlay) return
      canvas.width = image.naturalWidth
      canvas.height = image.naturalHeight
      overlay.width = image.naturalWidth
      overlay.height = image.naturalHeight
      const snapshot = document.createElement('canvas')
      snapshot.width = image.naturalWidth
      snapshot.height = image.naturalHeight
      snapshot.getContext('2d')?.drawImage(image, 0, 0)
      baseSnapshotRef.current = snapshot
      const context = canvas.getContext('2d')
      context?.drawImage(snapshot, 0, 0)
    }
    image.onerror = () => setError('Could not load this image for editing.')
    image.src = src
    return () => {
      alive = false
      image.onload = null
      image.onerror = null
      imageRef.current = null
      originalImageRef.current = null
      baseSnapshotRef.current = null
      activeStroke.current = null
      const canvas = canvasRef.current
      const overlay = overlayRef.current
      if (canvas) { canvas.width = 0; canvas.height = 0 }
      if (overlay) { overlay.width = 0; overlay.height = 0 }
    }
  }, [src])

  useEffect(() => {
    const base = canvasRef.current
    const overlay = overlayRef.current
    const baseContext = base?.getContext('2d')
    const overlayContext = overlay?.getContext('2d')
    if (!base || !overlay || !baseContext || !overlayContext) return
    baseContext.clearRect(0, 0, base.width, base.height)
    if (baseSnapshotRef.current) baseContext.drawImage(baseSnapshotRef.current, 0, 0)
    else if (imageRef.current) baseContext.drawImage(imageRef.current, 0, 0)
    overlayContext.clearRect(0, 0, overlay.width, overlay.height)
    for (const stroke of strokes) {
      if (stroke.erase) {
        drawStroke(baseContext, stroke)
        drawStroke(overlayContext, stroke)
      } else drawStroke(overlayContext, stroke)
    }
  }, [strokes])

  function drawStroke(context: CanvasRenderingContext2D, stroke: Stroke) {
    if (!stroke.points.length) return
    context.save()
    context.globalCompositeOperation = stroke.erase ? 'destination-out' : 'source-over'
    context.strokeStyle = stroke.color
    context.fillStyle = stroke.color
    context.lineWidth = stroke.size
    context.lineCap = 'round'
    context.lineJoin = 'round'
    if (stroke.points.length === 1) {
      context.beginPath()
      context.arc(stroke.points[0].x, stroke.points[0].y, stroke.size / 2, 0, Math.PI * 2)
      context.fill()
    } else {
      context.beginPath()
      context.moveTo(stroke.points[0].x, stroke.points[0].y)
      stroke.points.slice(1).forEach(point => context.lineTo(point.x, point.y))
      context.stroke()
    }
    context.restore()
  }

  function pointFromEvent(event: PointerEvent<HTMLCanvasElement>): Point {
    const canvas = event.currentTarget
    const rect = canvas.getBoundingClientRect()
    return {
      x: Math.max(0, Math.min(canvas.width, (event.clientX - rect.left) * canvas.width / rect.width)),
      y: Math.max(0, Math.min(canvas.height, (event.clientY - rect.top) * canvas.height / rect.height)),
    }
  }

  function pointerDown(event: React.PointerEvent<HTMLCanvasElement>) {
    if (!imageRef.current) return
    event.currentTarget.setPointerCapture(event.pointerId)
    const point = pointFromEvent(event)
    if (mode === 'crop') {
      cropStart.current = point
      setCrop({ x: point.x, y: point.y, width: 0, height: 0 })
      return
    }
    const stroke: Stroke = { points: [point], size: brushSize * (canvasRef.current?.width ?? 1000) / 900, erase: mode === 'eraser', color: brushColor }
    activeStroke.current = stroke
    if (mode === 'eraser') {
      const baseContext = canvasRef.current?.getContext('2d')
      const overlayContext = overlayRef.current?.getContext('2d')
      if (baseContext) drawStroke(baseContext, stroke)
      if (overlayContext) drawStroke(overlayContext, stroke)
    } else {
      const context = overlayRef.current?.getContext('2d')
      if (context) drawStroke(context, stroke)
    }
  }

  function pointerMove(event: React.PointerEvent<HTMLCanvasElement>) {
    const point = pointFromEvent(event)
    if (mode === 'crop' && cropStart.current) {
      const start = cropStart.current
      setCrop({ x: Math.min(start.x, point.x), y: Math.min(start.y, point.y), width: Math.abs(point.x - start.x), height: Math.abs(point.y - start.y) })
      return
    }
    const stroke = activeStroke.current
    if (!stroke) return
    const previous = stroke.points[stroke.points.length - 1]
    const distance = Math.hypot(point.x - previous.x, point.y - previous.y)
    if (distance < 1.5) return
    if (stroke.points.length >= 8192) {
      stroke.points = stroke.points.filter((_, index) => index % 2 === 0)
    }
    stroke.points.push(point)
    const segment = { ...stroke, points: [previous, point] }
    if (stroke.erase) {
      const baseContext = canvasRef.current?.getContext('2d')
      const overlayContext = overlayRef.current?.getContext('2d')
      if (baseContext) drawStroke(baseContext, segment)
      if (overlayContext) drawStroke(overlayContext, segment)
    } else {
      const context = overlayRef.current?.getContext('2d')
      if (context) drawStroke(context, segment)
    }
  }

  function pointerUp() {
    if (cropStart.current) {
      cropStart.current = null
      return
    }
    if (activeStroke.current) {
      setStrokes(current => [...current.slice(-29), activeStroke.current as Stroke])
      setRedo([])
      activeStroke.current = null
    }
  }

  function undo() {
    if (!strokes.length) return
    setRedo(items => [...items, strokes[strokes.length - 1]])
    setStrokes(strokes.slice(0, -1))
  }

  function redoStroke() {
    if (!redo.length) return
    setStrokes(items => [...items, redo[redo.length - 1]])
    setRedo(redo.slice(0, -1))
  }

  function resetAdjustments() {
    setBrightness(100); setContrast(100); setSaturation(100)
  }

  function resetAll() {
    const original = originalImageRef.current
    const canvas = canvasRef.current
    const overlay = overlayRef.current
    if (original && canvas && overlay) {
      imageRef.current = original
      const snapshot = document.createElement('canvas')
      snapshot.width = original.naturalWidth
      snapshot.height = original.naturalHeight
      snapshot.getContext('2d')?.drawImage(original, 0, 0)
      baseSnapshotRef.current = snapshot
      canvas.width = original.naturalWidth
      canvas.height = original.naturalHeight
      overlay.width = original.naturalWidth
      overlay.height = original.naturalHeight
      canvas.getContext('2d')?.drawImage(original, 0, 0)
      overlay.getContext('2d')?.clearRect(0, 0, overlay.width, overlay.height)
      setOutputWidth(original.naturalWidth)
      setOutputHeight(original.naturalHeight)
    }
    setResizeEnabled(false)
    setCrop(null)
    setStrokes([])
    setRedo([])
    resetAdjustments()
    setTransformNote('All edits reset to the original image.')
    setError('')
  }

  async function transformImage(kind: 'rotate-right' | 'rotate-left' | 'flip-horizontal' | 'flip-vertical') {
    const source = canvasRef.current
    const overlay = overlayRef.current
    if (!source || !overlay || transforming) return
    setTransforming(true)
    setError('')
    try {
      const merged = document.createElement('canvas')
      merged.width = source.width
      merged.height = source.height
      const mergedContext = merged.getContext('2d')
      if (!mergedContext) throw new Error('Could not prepare the image transform.')
      mergedContext.drawImage(source, 0, 0)
      mergedContext.drawImage(overlay, 0, 0)

      const rotated = kind === 'rotate-right' || kind === 'rotate-left'
      const nextWidth = rotated ? merged.height : merged.width
      const nextHeight = rotated ? merged.width : merged.height
      const output = document.createElement('canvas')
      output.width = nextWidth
      output.height = nextHeight
      const context = output.getContext('2d')
      if (!context) throw new Error('Could not prepare the transformed image.')
      if (kind === 'rotate-right') {
        context.translate(nextWidth, 0)
        context.rotate(Math.PI / 2)
      } else if (kind === 'rotate-left') {
        context.translate(0, nextHeight)
        context.rotate(-Math.PI / 2)
      } else if (kind === 'flip-horizontal') {
        context.translate(nextWidth, 0)
        context.scale(-1, 1)
      } else {
        context.translate(0, nextHeight)
        context.scale(1, -1)
      }
      context.drawImage(merged, 0, 0)
      const blob = await new Promise<Blob>((resolve, reject) => output.toBlob(value => value ? resolve(value) : reject(new Error('Could not encode the transformed image.')), 'image/png'))
      const objectUrl = URL.createObjectURL(blob)
      const transformedImage = new Image()
      await new Promise<void>((resolve, reject) => {
        transformedImage.onload = () => resolve()
        transformedImage.onerror = () => reject(new Error('Could not reload the transformed image.'))
        transformedImage.src = objectUrl
      }).finally(() => URL.revokeObjectURL(objectUrl))
      imageRef.current = transformedImage
      source.width = nextWidth
      source.height = nextHeight
      overlay.width = nextWidth
      overlay.height = nextHeight
      source.getContext('2d')?.drawImage(transformedImage, 0, 0)
      baseSnapshotRef.current = output
      overlay.getContext('2d')?.clearRect(0, 0, nextWidth, nextHeight)
      setStrokes([])
      setRedo([])
      setCrop(null)
      setOutputWidth(nextWidth)
      setOutputHeight(nextHeight)
      setTransformNote('Transform applied. The editor history was reset; your original gallery image remains unchanged.')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not transform the image.')
    } finally {
      setTransforming(false)
    }
  }

  function applyCrop() {
    const source = canvasRef.current
    const overlay = overlayRef.current
    if (!source || !overlay || !crop || crop.width < 2 || crop.height < 2) return
    const left = Math.max(0, Math.min(source.width - 1, Math.floor(crop.x)))
    const top = Math.max(0, Math.min(source.height - 1, Math.floor(crop.y)))
    const right = Math.max(left + 1, Math.min(source.width, Math.ceil(crop.x + crop.width)))
    const bottom = Math.max(top + 1, Math.min(source.height, Math.ceil(crop.y + crop.height)))
    const width = right - left
    const height = bottom - top
    const baseCrop = document.createElement('canvas')
    const overlayCrop = document.createElement('canvas')
    baseCrop.width = overlayCrop.width = width
    baseCrop.height = overlayCrop.height = height
    baseCrop.getContext('2d')?.drawImage(source, left, top, width, height, 0, 0, width, height)
    overlayCrop.getContext('2d')?.drawImage(overlay, left, top, width, height, 0, 0, width, height)
    source.width = overlay.width = width
    source.height = overlay.height = height
    source.getContext('2d')?.drawImage(baseCrop, 0, 0)
    overlay.getContext('2d')?.drawImage(overlayCrop, 0, 0)
    baseSnapshotRef.current = baseCrop
    setStrokes([])
    setRedo([])
    setCrop(null)
    setOutputWidth(width)
    setOutputHeight(height)
    setTransformNote('Crop applied to the working image. Your original gallery image remains unchanged.')
  }

  async function save() {
    const source = canvasRef.current
    const overlay = overlayRef.current
    if (!source || !overlay || !imageRef.current) return
    setSaving(true); setError('')
    try {
      const selected = crop && crop.width >= 2 && crop.height >= 2
        ? crop
        : { x: 0, y: 0, width: source.width, height: source.height }
      const output = document.createElement('canvas')
      output.width = resizeEnabled ? Math.max(1, Math.min(4096, Math.round(outputWidth))) : Math.max(1, Math.round(selected.width))
      output.height = resizeEnabled ? Math.max(1, Math.min(4096, Math.round(outputHeight))) : Math.max(1, Math.round(selected.height))
      const context = output.getContext('2d')
      if (!context) throw new Error('Your browser could not prepare the edited image.')
      context.filter = `brightness(${brightness}%) contrast(${contrast}%) saturate(${saturation}%)`
      context.drawImage(source, selected.x, selected.y, selected.width, selected.height, 0, 0, output.width, output.height)
      context.drawImage(overlay, selected.x, selected.y, selected.width, selected.height, 0, 0, output.width, output.height)
      context.filter = 'none'
      const blob = await new Promise<Blob>((resolve, reject) => output.toBlob(value => value ? resolve(value) : reject(new Error('Could not encode the edited image.')), 'image/png'))
      const response = await fetch(API + '/api/tools/comfyui/manual-edits', {
        method: 'POST',
        headers: { 'Content-Type': 'image/png' },
        body: blob,
      })
      if (!response.ok) {
        let message = 'Could not save the edited image (' + response.status + ').'
        try { message = (await response.json()).detail ?? message } catch { /* ignore */ }
        throw new Error(message)
      }
      const saved = await response.json() as { id: string; filename: string }
      onSaved({ ...saved, url: API + '/api/tools/comfyui/manual-edits/' + saved.id })
      onClose()
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : 'Could not save the edited image.')
    } finally { setSaving(false) }
  }

  return <div className="manual-editor-backdrop" role="presentation">
    <section className="manual-editor" role="dialog" aria-modal="true" aria-label="Manual image editor">
      <header className="manual-editor-header"><div><span>NON-DESTRUCTIVE IMAGE EDITING</span><h2>Manual Edit</h2><small>{title}</small></div><button onClick={onClose} aria-label="Close editor">×</button></header>
      <div className="manual-editor-layout">
        <div className="manual-editor-stage">
          <div className="manual-canvas-wrap" style={{ filter: `brightness(${brightness}%) contrast(${contrast}%) saturate(${saturation}%)` }}>
            <canvas ref={canvasRef} className="manual-base-canvas"/>
            <canvas ref={overlayRef} className="manual-overlay-canvas" onPointerDown={pointerDown} onPointerMove={pointerMove} onPointerUp={pointerUp} onPointerCancel={pointerUp}/>
            {crop && canvasRef.current && <div className="manual-crop-selection" style={{ left: (crop.x / canvasRef.current.width * 100) + '%', top: (crop.y / canvasRef.current.height * 100) + '%', width: (crop.width / canvasRef.current.width * 100) + '%', height: (crop.height / canvasRef.current.height * 100) + '%' }} />}
          </div>
        </div>
        <aside className="manual-editor-tools">
          <div className="manual-tool-tabs">
            <button className={mode === 'crop' ? 'active' : ''} onClick={() => setMode('crop')}>Crop</button>
            <button className={mode === 'brush' ? 'active' : ''} onClick={() => setMode('brush')}>Brush</button>
            <button className={mode === 'eraser' ? 'active' : ''} onClick={() => setMode('eraser')}>Eraser</button>
          </div>
          {mode === 'crop' && <div className="manual-tool-section"><h3>CROP SELECTION</h3><p>{crop && crop.width >= 2 && crop.height >= 2 ? `Selected ${Math.round(crop.width)} × ${Math.round(crop.height)} px` : 'Drag on the image to select the area to keep.'}</p><div className="manual-transform-actions"><button onClick={applyCrop} disabled={!crop || crop.width < 2 || crop.height < 2}>Apply crop</button><button onClick={() => setCrop(null)} disabled={!crop}>Clear selection</button></div></div>}
          <div className="manual-tool-section"><h3>TRANSFORM & SIZE</h3>
            <div className="manual-transform-actions">
              <button onClick={() => void transformImage('rotate-left')} disabled={transforming}>↶ Rotate</button>
              <button onClick={() => void transformImage('rotate-right')} disabled={transforming}>↷ Rotate</button>
              <button onClick={() => void transformImage('flip-horizontal')} disabled={transforming}>Flip H</button>
              <button onClick={() => void transformImage('flip-vertical')} disabled={transforming}>Flip V</button>
            </div>
            <label className="manual-resize-toggle"><input type="checkbox" checked={resizeEnabled} onChange={event => setResizeEnabled(event.target.checked)}/> Resize output</label>
            {resizeEnabled && <div className="manual-resize-fields">
              <label>Width<input type="number" min="1" max="4096" value={outputWidth} onChange={event => setOutputWidth(Math.max(1, Math.min(4096, Number(event.target.value) || 1)))}/></label>
              <label>Height<input type="number" min="1" max="4096" value={outputHeight} onChange={event => setOutputHeight(Math.max(1, Math.min(4096, Number(event.target.value) || 1)))}/></label>
            </div>}
            <p>Rotate and flip apply to the current edit. Resizing is applied when saving.</p>
          </div>
          <div className="manual-tool-section"><h3>ADJUSTMENTS</h3>
            <label>Brightness <output>{brightness}%</output><input type="range" min="0" max="200" value={brightness} onChange={event => setBrightness(Number(event.target.value))}/></label>
            <label>Contrast <output>{contrast}%</output><input type="range" min="0" max="200" value={contrast} onChange={event => setContrast(Number(event.target.value))}/></label>
            <label>Saturation <output>{saturation}%</output><input type="range" min="0" max="200" value={saturation} onChange={event => setSaturation(Number(event.target.value))}/></label>
            <button className="manual-quiet-button" onClick={resetAdjustments}>Reset adjustments</button>
          </div>
          {(mode === 'brush' || mode === 'eraser') && <div className="manual-tool-section"><h3>{mode === 'brush' ? 'BRUSH' : 'ERASER'}</h3><label>Size <output>{brushSize}px</output><input type="range" min="4" max="100" value={brushSize} onChange={event => setBrushSize(Number(event.target.value))}/></label>{mode === 'brush' && <label>Color <input className="manual-color-input" type="color" value={brushColor} onChange={event => setBrushColor(event.target.value)}/></label>}<p>Brush paints on a separate layer; eraser removes pixels. Saving always creates a separate copy.</p></div>}
          <div className="manual-history-actions"><button onClick={undo} disabled={!strokes.length}>↶ Undo</button><button onClick={redoStroke} disabled={!redo.length}>↷ Redo</button><button onClick={resetAll}>Reset all</button></div>
          <p className="manual-editor-note">Edits are applied to a new copy. Your original gallery image is never changed.</p>
          {transformNote && <p className="manual-editor-note">{transformNote}</p>}
          {error && <p className="manual-editor-error">{error}</p>}
          <div className="manual-editor-footer"><button onClick={onClose}>Cancel</button><button className="manual-save-button" onClick={() => void save()} disabled={saving || transforming}>{saving ? 'Saving…' : transforming ? 'Transforming…' : 'Save edited copy'}</button></div>
        </aside>
      </div>
    </section>
  </div>
}
