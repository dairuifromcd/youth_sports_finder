import Foundation
import Vision
import AppKit
let path = CommandLine.arguments[1]
let url = URL(fileURLWithPath: path)
let request = VNRecognizeTextRequest()
request.recognitionLevel = .accurate
request.usesLanguageCorrection = false
let handler = VNImageRequestHandler(url: url, options: [:])
do {
    try handler.perform([request])
    for item in request.results ?? [] {
        if let text = item.topCandidates(1).first, text.confidence >= 0.7 { print(text.string) }
    }
} catch { exit(1) }
