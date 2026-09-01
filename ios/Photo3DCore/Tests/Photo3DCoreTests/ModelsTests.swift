import Foundation
import Testing
@testable import Photo3DCore

@Suite struct ModelsTests {
    @Test func sessionRoundTripsThroughJSONWithISODates() throws {
        let date = Date(timeIntervalSince1970: 1_787_928_612) // 2026-08-28T14:50:12Z
        let session = CaptureSession(name: "Vaso", createdAt: date, preset: .high,
                                     photos: [PhotoRecord(filename: "IMG_0001.jpg", byteCount: 10)],
                                     localStatus: .captured)
        let data = try CaptureSession.makeEncoder().encode(session)
        let json = String(decoding: data, as: UTF8.self)
        #expect(json.contains("\"createdAt\" : \"2026-08-28T14:50:12Z\""))
        #expect(json.contains("\"preset\" : \"high\""))
        let back = try CaptureSession.makeDecoder().decode(CaptureSession.self, from: data)
        #expect(back == session)
    }

    @Test func engineOpenSiDecodifica() throws {
        // `engine` è una String semplice: nessun caso d'enum da aggiungere per il terzo motore.
        let json = #"{"id":"0F1B2C3D-0000-4000-8000-000000000001","name":"Vaso","createdAt":"2026-08-28T14:50:12Z","preset":"medium","engine":"open"}"#
        let session = try CaptureSession.makeDecoder().decode(CaptureSession.self, from: Data(json.utf8))
        #expect(session.engine == "open")
    }

    @Test func nextPhotoFilenameUsesMaxIndexPlusOne() {
        var s = CaptureSession(name: "x", preset: .medium)
        #expect(s.nextPhotoFilename() == "IMG_0001.jpg")
        s.photos = [PhotoRecord(filename: "IMG_0001.jpg", byteCount: 1), PhotoRecord(filename: "IMG_0007.jpg", byteCount: 1)]
        #expect(s.nextPhotoFilename() == "IMG_0008.jpg")
        #expect(s.photoCount == 2)
    }

    @Test func serverStatusDecodesServerJSON() throws {
        let json = """
        {"id":"ABC","name":"Vaso","createdAt":"2026-08-28T14:30:12Z","preset":"high","device":"iPhone",
         "status":"processing","stage":"matchPhotos","progress":42.5,"error":null,"outputs":{},"stats":{},
         "directory":"/Volumes/SSD/Photo3D/2026-08-28_143012_vaso","expectedPhotoCount":3,
         "photos":{"IMG_0001.jpg":10,"IMG_0002.jpg":11},"photoCount":2,"receivedAt":"2026-08-28T14:31:00Z"}
        """
        let st = try CaptureSession.makeDecoder().decode(ServerStatus.self, from: Data(json.utf8))
        #expect(st.status == .processing)
        #expect(st.status.isBusy)
        #expect(st.stage == "matchPhotos")
        #expect(st.progress == 42.5)
        #expect(st.photos == ["IMG_0001.jpg": 10, "IMG_0002.jpg": 11])
        #expect(st.error == nil)
        #expect(st.outputs?.isEmpty == true)
    }

    @Test func serverStatusDecodesDoneWithOutputs() throws {
        let json = """
        {"id":"ABC","name":"Vaso","status":"done","stage":"done","progress":100.0,"photoCount":1,"photos":{"a.jpg":1},
         "outputs":{"model":"/x/model.obj","project":"/x/project.psx"},"stats":{"faces":1200,"camerasAligned":3,"camerasTotal":3}}
        """
        let st = try CaptureSession.makeDecoder().decode(ServerStatus.self, from: Data(json.utf8))
        #expect(st.status == .done && !st.status.isBusy)
        #expect(st.outputs?["model"] == "/x/model.obj")
        #expect(st.stats?["faces"] == 1200)
    }

    @Test func endpointBaseURL() {
        #expect(ServerEndpoint(host: "172.16.13.84", port: 8765).baseURL.absoluteString == "http://172.16.13.84:8765")
        #expect(ServerEndpoint(host: "fe80::1", port: 8765).baseURL.absoluteString == "http://[fe80::1]:8765")
        #expect(ServerEndpoint(name: "MacBook", host: "1.2.3.4", port: 1).displayName == "MacBook")
        #expect(ServerEndpoint(host: "1.2.3.4", port: 1).displayName == "1.2.3.4:1")
    }

    @Test func presetLabelsAreItalian() {
        #expect(ProcessingPreset.allCases.map(\.rawValue) == ["preview", "medium", "high"])
        #expect(ProcessingPreset.medium.label == "Media")
    }
}

extension ModelsTests {
    @Test func baseURLConHostVuotoNonEsplode() throws {
        // Primo avvio: nessun endpoint salvato. Su iPadOS 26 "http://:8765" non è un URL
        // valido e il force-unwrap faceva crashare l'app 150 ms dopo il lancio (TestFlight,
        // installazione vergine). Il modello deve restituire un URL morto, mai fermare l'app.
        let vuoto = ServerEndpoint(host: "", port: 8765)
        _ = vuoto.baseURL   // non deve trap-are
        #expect(vuoto.baseURL.absoluteString.hasPrefix("http"))
    }

    @Test func baseURLNormaliRestanoGiusti() throws {
        #expect(ServerEndpoint(host: "172.16.13.84", port: 8765).baseURL.absoluteString == "http://172.16.13.84:8765")
        #expect(ServerEndpoint(host: "https://xyz.trycloudflare.com", port: 8765).baseURL.absoluteString == "https://xyz.trycloudflare.com")
        #expect(ServerEndpoint(host: "fe80::1", port: 8765).baseURL.absoluteString == "http://[fe80::1]:8765")
    }
}

extension ModelsTests {
    private func plyAscii() -> Data {
        Data("""
        ply
        format ascii 1.0
        element vertex 3
        property float x
        property float y
        property float z
        property uchar red
        property uchar green
        property uchar blue
        end_header
        0 0 0 255 0 0
        1 0 0 0 255 0
        0 1 0 0 0 255
        """.utf8)
    }

    @Test func plyAsciiConColori() throws {
        let n = try NuvolaPLY.carica(da: plyAscii())
        #expect(n.punti.count == 3)
        #expect(n.colori?.count == 3)
        #expect(n.punti[1] == SIMD3<Float>(1, 0, 0))
        #expect(n.colori?[0] == SIMD3<Float>(1, 0, 0))
    }

    @Test func plyBinarioConProprietaExtraDaSaltare() throws {
        // binary_little_endian con una proprietà "confidence" in mezzo, come Metashape
        let testa = ["ply", "format binary_little_endian 1.0", "element vertex 2",
                     "property float x", "property float y", "property float z",
                     "property uchar red", "property uchar green", "property uchar blue",
                     "property float confidence", "end_header", ""].joined(separator: "\n")
        var d = Data(testa.utf8)   // finisce esattamente con "end_header\n"
        func f(_ v: Float) -> [UInt8] { withUnsafeBytes(of: v.bitPattern.littleEndian) { Array($0) } }
        d.append(contentsOf: f(1) + f(2) + f(3) + [10, 20, 30] + f(0.9))
        d.append(contentsOf: f(4) + f(5) + f(6) + [40, 50, 60] + f(0.1))
        let n = try NuvolaPLY.carica(da: d)
        #expect(n.punti == [SIMD3<Float>(1, 2, 3), SIMD3<Float>(4, 5, 6)])
        #expect(n.colori?[1] == SIMD3<Float>(40.0/255, 50.0/255, 60.0/255))
    }

    @Test func plySottocampionaOltreIlTetto() throws {
        let n = try NuvolaPLY.carica(da: plyAscii(), massimoPunti: 1)
        #expect(n.punti.count == 1)   // passo 3: resta il primo
    }

    @Test func plyRifiutaFormatiIgnoti() {
        let d = Data("ply\nformat binary_big_endian 1.0\nend_header\n".utf8)
        #expect(throws: NuvolaPLY.Errore.self) { try NuvolaPLY.carica(da: d) }
    }
}
