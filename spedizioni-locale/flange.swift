import PDFKit
import AppKit
import Vision
// una immagine per pagina; sulla prima riga di stdout di ogni pagina: file, titolo e testo
let d = PDFDocument(url: URL(fileURLWithPath: CommandLine.arguments[1]))!
let out = CommandLine.arguments[2]
var tutte: [[String:Any]] = []
for i in 0..<d.pageCount {
  let p = d.page(at:i)!; let b = p.bounds(for:.mediaBox)
  let k: CGFloat = 1800.0/b.width
  let W = 1800, H = Int(b.height*k)
  let c = CGContext(data:nil,width:W,height:H,bitsPerComponent:8,bytesPerRow:0,space:CGColorSpaceCreateDeviceRGB(),bitmapInfo:CGImageAlphaInfo.premultipliedLast.rawValue)!
  c.setFillColor(CGColor(red:1,green:1,blue:1,alpha:1)); c.fill(CGRect(x:0,y:0,width:W,height:H))
  c.scaleBy(x:k,y:k); p.draw(with:.mediaBox,to:c)
  let img = c.makeImage()!
  let req = VNRecognizeTextRequest(); req.recognitionLevel = .accurate; req.usesLanguageCorrection = false
  try! VNImageRequestHandler(cgImage:img).perform([req])
  let testo = (req.results ?? []).map { $0.topCandidates(1)[0].string }
  let nome = "p\(i+1).jpg"
  try! NSBitmapImageRep(cgImage:img).representation(using:.jpeg,properties:[.compressionFactor:0.8])!.write(to:URL(fileURLWithPath:"\(out)/\(nome)"))
  tutte.append(["file":nome,"pagina":i+1,"testo":testo])
}
try! JSONSerialization.data(withJSONObject:tutte).write(to:URL(fileURLWithPath:"\(out)/../flange.json"))
print("pagine", tutte.count)
