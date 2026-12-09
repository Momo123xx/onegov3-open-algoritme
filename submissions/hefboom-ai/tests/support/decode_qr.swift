// Decode QR codes from PNG files with the macOS Vision framework.
// Usage: swift decode_qr.swift image1.png [image2.png ...]
// Prints one decoded payload per line (empty line when nothing was found).

import CoreImage
import Foundation
import Vision

for path in CommandLine.arguments.dropFirst() {
    guard let image = CIImage(contentsOf: URL(fileURLWithPath: path)) else {
        print("")
        continue
    }
    let request = VNDetectBarcodesRequest()
    request.symbologies = [.qr]
    let handler = VNImageRequestHandler(ciImage: image, options: [:])
    do {
        try handler.perform([request])
    } catch {
        print("")
        continue
    }
    let payloads = (request.results ?? []).compactMap { $0.payloadStringValue }
    print(payloads.first ?? "")
}
