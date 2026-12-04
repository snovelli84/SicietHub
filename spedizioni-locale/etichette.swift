import PDFKit
import AppKit
import Vision
let out = CommandLine.arguments[1]
var tutte: [[String:Any]] = []
for (nf,f) in CommandLine.arguments.dropFirst(2).enumerated() {
  let d = PDFDocument(url: URL(fileURLWithPath: f))!
  for i in 0..<d.pageCount {
    let p = d.page(at:i)!; let b = p.bounds(for:.mediaBox)
    for (q,(x0,y0)) in [(64.0,48.0),(456.0,48.0),(64.0,328.0),(456.0,328.0)].enumerated() {
      let w = 346.0, h = 219.0, k = 4.0
      let W = Int(w*k), H = Int(h*k)
      let c = CGContext(data:nil,width:W,height:H,bitsPerComponent:8,bytesPerRow:0,space:CGColorSpaceCreateDeviceRGB(),bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue)!
      c.setFillColor(CGColor(red:1,green:1,blue:1,alpha:1)); c.fill(CGRect(x:0,y:0,width:W,height:H))
      c.scaleBy(x:k,y:k); c.translateBy(x: -x0, y: -(Double(b.height) - y0 - h))
      p.draw(with:.mediaBox,to:c)
      let img = c.makeImage()!
      // parte destra: i dati
      let dati = img.cropping(to: CGRect(x: Int(Double(W)*0.555), y: 0, width: Int(Double(W)*0.445), height: H))!
      let req = VNRecognizeTextRequest(); req.recognitionLevel = .accurate; req.usesLanguageCorrection = false
      try! VNImageRequestHandler(cgImage:dati).perform([req])
      let parole = (req.results ?? []).map { o -> [Any] in [o.topCandidates(1)[0].string, Double(o.boundingBox.minX), 1-Double(o.boundingBox.midY)] }
      if parole.isEmpty { continue }
      let nome = "f\(nf)-p\(i+1)-\(q).jpg"
      try! NSBitmapImageRep(cgImage:img).representation(using:.jpeg,properties:[.compressionFactor:0.82])!.write(to:URL(fileURLWithPath:"\(out)/\(nome)"))
      tutte.append(["file":nome,"fonte":nf,"pagina":i+1,"posto":q,"parole":parole])
    }
  }
}
try! JSONSerialization.data(withJSONObject:tutte).write(to:URL(fileURLWithPath:"\(out)/../carte.json"))
print("carte", tutte.count)
