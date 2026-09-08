import CoreImage.CIFilterBuiltins
import SwiftUI

/// QR dell'indirizzo del server: sull'iPhone basta inquadrarlo per avere host, porta
/// e — se impostato — la parola d'ordine, così non va copiata a mano.
struct QRCodeView: View {
    let text: String
    var side: CGFloat = 140

    var body: some View {
        Group {
            if let image = Self.make(text) {
                Image(nsImage: image).interpolation(.none).resizable()
            } else {
                Rectangle().fill(.quaternary)
            }
        }
        .frame(width: side, height: side)
        .background(.white)
        .clipShape(RoundedRectangle(cornerRadius: 6))
    }

    /// Il testo che finisce nel QR: indirizzo e, se c'è, token come parametro `t`.
    static func testo(indirizzo: String, token: String) -> String {
        guard !token.isEmpty else { return indirizzo }
        let separatore = indirizzo.contains("?") ? "&" : "?"
        // lettere, cifre e "-_.~" passano così come sono: il token è un UUID e i trattini
        // codificati come %2D l'app Android li prendeva alla lettera (token «sbagliato»)
        var ammessi = CharacterSet.alphanumerics
        ammessi.insert(charactersIn: "-_.~")
        let ripulito = token.addingPercentEncoding(withAllowedCharacters: ammessi) ?? token
        return indirizzo + separatore + "t=" + ripulito
    }

    static func make(_ text: String) -> NSImage? {
        let filter = CIFilter.qrCodeGenerator()
        filter.message = Data(text.utf8)
        filter.correctionLevel = "M"
        guard let output = filter.outputImage else { return nil }
        let scaled = output.transformed(by: CGAffineTransform(scaleX: 10, y: 10))
        let context = CIContext()
        guard let cg = context.createCGImage(scaled, from: scaled.extent) else { return nil }
        return NSImage(cgImage: cg, size: NSSize(width: scaled.extent.width, height: scaled.extent.height))
    }
}
