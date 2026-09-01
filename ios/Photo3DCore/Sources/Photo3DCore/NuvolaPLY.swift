import Foundation

/// Nuvola di punti letta da un PLY (ascii o binary_little_endian), con i colori per vertice.
/// Copre i PLY che i tre motori scrivono davvero: proprietà x/y/z float o double,
/// red/green/blue uchar (facoltative), altre proprietà saltate calcolando il passo.
public struct NuvolaPLY: Sendable {
    public let punti: [SIMD3<Float>]
    public let colori: [SIMD3<Float>]?    // 0…1, pronti per SceneKit

    public enum Errore: Swift.Error, Equatable {
        case nonPLY
        case formatoNonSupportato(String)
        case intestazioneRotta
    }

    /// `massimoPunti`: le nuvole Metashape ad alta qualità superano i 10 milioni di punti —
    /// troppi per un iPad. Sopra il tetto si tiene un punto ogni N, uniforme.
    public static func carica(da dati: Data, massimoPunti: Int = 3_000_000) throws -> NuvolaPLY {
        guard let fineIntestazione = dati.range(of: Data("end_header\n".utf8)) else {
            throw Errore.intestazioneRotta
        }
        guard let testa = String(data: dati[..<fineIntestazione.lowerBound], encoding: .ascii),
              testa.hasPrefix("ply") else { throw Errore.nonPLY }

        var binario = false
        if testa.contains("format binary_little_endian") { binario = true }
        else if testa.contains("format ascii") { binario = false }
        else { throw Errore.formatoNonSupportato("solo ascii o binary_little_endian") }

        // proprietà del solo elemento vertex, nell'ordine del file
        var totale = 0
        var proprieta: [(nome: String, byte: Int, doppia: Bool)] = []
        var dentroVertex = false
        for riga in testa.split(separator: "\n") {
            let p = riga.split(separator: " ").map(String.init)
            if p.first == "element" {
                dentroVertex = (p.count == 3 && p[1] == "vertex")
                if dentroVertex { totale = Int(p[2]) ?? 0 }
            } else if dentroVertex, p.count == 3, p[0] == "property" {
                let byte: Int
                switch p[1] {
                case "float", "float32", "int", "int32", "uint", "uint32": byte = 4
                case "double", "float64": byte = 8
                case "uchar", "uint8", "char", "int8": byte = 1
                case "short", "ushort", "int16", "uint16": byte = 2
                default: throw Errore.formatoNonSupportato("proprietà \(p[1])")
                }
                proprieta.append((p[2], byte, p[1] == "double" || p[1] == "float64"))
            }
        }
        guard totale > 0,
              let ix = proprieta.firstIndex(where: { $0.nome == "x" }),
              let iy = proprieta.firstIndex(where: { $0.nome == "y" }),
              let iz = proprieta.firstIndex(where: { $0.nome == "z" }) else {
            throw Errore.intestazioneRotta
        }
        let ir = proprieta.firstIndex { $0.nome == "red" || $0.nome == "r" }
        let ig = proprieta.firstIndex { $0.nome == "green" || $0.nome == "g" }
        let ib = proprieta.firstIndex { $0.nome == "blue" || $0.nome == "b" }
        let conColori = ir != nil && ig != nil && ib != nil

        let passo = max(1, totale / massimoPunti)
        var punti: [SIMD3<Float>] = []
        var colori: [SIMD3<Float>] = []
        punti.reserveCapacity(min(totale, massimoPunti) + 1)

        let corpo = dati[fineIntestazione.upperBound...]
        if binario {
            let stride = proprieta.reduce(0) { $0 + $1.byte }
            var scostamenti: [Int] = []
            var acc = 0
            for pr in proprieta { scostamenti.append(acc); acc += pr.byte }
            try corpo.withUnsafeBytes { (grezzo: UnsafeRawBufferPointer) in
                guard grezzo.count >= totale * stride else { throw Errore.intestazioneRotta }
                let base = grezzo.baseAddress!
                func numero(_ i: Int, riga: Int) -> Float {
                    let p = base + riga * stride + scostamenti[i]
                    if proprieta[i].doppia { return Float(p.loadUnaligned(as: Double.self)) }
                    if proprieta[i].byte == 4 { return p.loadUnaligned(as: Float.self) }
                    return Float(p.loadUnaligned(as: UInt8.self))
                }
                var riga = 0
                while riga < totale {
                    punti.append(.init(numero(ix, riga: riga), numero(iy, riga: riga), numero(iz, riga: riga)))
                    if conColori {
                        colori.append(.init(numero(ir!, riga: riga) / 255,
                                            numero(ig!, riga: riga) / 255,
                                            numero(ib!, riga: riga) / 255))
                    }
                    riga += passo
                }
            }
        } else {
            guard let testo = String(data: corpo, encoding: .ascii) else { throw Errore.intestazioneRotta }
            var riga = 0
            for lineaSub in testo.split(separator: "\n", omittingEmptySubsequences: true) {
                if riga >= totale { break }
                defer { riga += 1 }
                if riga % passo != 0 { continue }
                let v = lineaSub.split(separator: " ").compactMap { Float($0) }
                guard v.count >= proprieta.count else { continue }
                punti.append(.init(v[ix], v[iy], v[iz]))
                if conColori { colori.append(.init(v[ir!] / 255, v[ig!] / 255, v[ib!] / 255)) }
            }
        }
        return NuvolaPLY(punti: punti, colori: conColori ? colori : nil)
    }
}
