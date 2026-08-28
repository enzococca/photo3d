import Photo3DCore
import SwiftUI
import UIKit

/// Zoom e tocco con UIScrollView: la conversione delle coordinate è quella di UIKit,
/// deterministica a qualunque ingrandimento (con scaleEffect di SwiftUI i tocchi
/// zoomati finivano nel posto sbagliato sul device).
struct ZoomableTapView: UIViewRepresentable {
    let image: UIImage
    var points: [NormalizedPoint]
    var onTap: (NormalizedPoint) -> Void

    func makeCoordinator() -> Coordinator { Coordinator() }

    func makeUIView(context: Context) -> LayoutScrollView {
        let scroll = LayoutScrollView()
        scroll.maximumZoomScale = 16
        scroll.minimumZoomScale = 1
        scroll.showsVerticalScrollIndicator = false
        scroll.showsHorizontalScrollIndicator = false
        scroll.backgroundColor = .clear
        scroll.delegate = context.coordinator
        let iv = UIImageView(image: image)
        iv.contentMode = .scaleToFill
        iv.isUserInteractionEnabled = true
        scroll.addSubview(iv)
        context.coordinator.scroll = scroll
        context.coordinator.imageView = iv
        scroll.onLayout = { [weak coordinator = context.coordinator] in coordinator?.fitIfNeeded() }

        let doubleTap = UITapGestureRecognizer(target: context.coordinator,
                                               action: #selector(Coordinator.doubleTapped(_:)))
        doubleTap.numberOfTapsRequired = 2
        iv.addGestureRecognizer(doubleTap)
        let tap = UITapGestureRecognizer(target: context.coordinator,
                                         action: #selector(Coordinator.tapped(_:)))
        tap.require(toFail: doubleTap)
        iv.addGestureRecognizer(tap)
        return scroll
    }

    func updateUIView(_ scroll: LayoutScrollView, context: Context) {
        let co = context.coordinator
        co.onTap = onTap
        if co.imageView?.image !== image {
            co.imageView?.image = image
            co.fittedFor = .zero          // ricalcola la cornice per la nuova foto
            scroll.setZoomScale(1, animated: false)
            co.fitIfNeeded()
        }
        co.points = points
        co.redraw()
    }

    final class LayoutScrollView: UIScrollView {
        var onLayout: (() -> Void)?
        override func layoutSubviews() {
            super.layoutSubviews()
            onLayout?()
        }
    }

    final class Coordinator: NSObject, UIScrollViewDelegate {
        weak var scroll: UIScrollView?
        weak var imageView: UIImageView?
        var onTap: ((NormalizedPoint) -> Void)?
        var points: [NormalizedPoint] = []
        var fittedFor: CGSize = .zero
        private var shapes: [CAShapeLayer] = []

        func fitIfNeeded() {
            guard let scroll, let iv = imageView, let img = iv.image,
                  scroll.bounds.size != .zero, scroll.bounds.size != fittedFor else { return }
            fittedFor = scroll.bounds.size
            let bounds = scroll.bounds.size
            let ratio = min(bounds.width / img.size.width, bounds.height / img.size.height)
            let fit = CGSize(width: img.size.width * ratio, height: img.size.height * ratio)
            scroll.setZoomScale(1, animated: false)
            iv.frame = CGRect(origin: .zero, size: fit)
            scroll.contentSize = fit
            center()
            redraw()
        }

        private func center() {
            guard let scroll else { return }
            let dx = max(0, (scroll.bounds.width - scroll.contentSize.width) / 2)
            let dy = max(0, (scroll.bounds.height - scroll.contentSize.height) / 2)
            scroll.contentInset = UIEdgeInsets(top: dy, left: dx, bottom: dy, right: dx)
        }

        func viewForZooming(in scrollView: UIScrollView) -> UIView? { imageView }

        func scrollViewDidZoom(_ scrollView: UIScrollView) {
            center()
            redraw()
        }

        @objc func tapped(_ g: UITapGestureRecognizer) {
            guard let iv = imageView, iv.bounds.width > 0, iv.bounds.height > 0 else { return }
            let p = g.location(in: iv)
            let x = min(max(p.x / iv.bounds.width, 0), 1)
            let y = min(max(p.y / iv.bounds.height, 0), 1)
            onTap?(NormalizedPoint(x: Double(x), y: Double(y)))
        }

        @objc func doubleTapped(_ g: UITapGestureRecognizer) {
            guard let scroll, let iv = imageView else { return }
            if scroll.zoomScale > 1.01 {
                scroll.setZoomScale(1, animated: true)
            } else {
                let p = g.location(in: iv)
                let w = iv.bounds.width / 4, h = iv.bounds.height / 4
                scroll.zoom(to: CGRect(x: p.x - w / 2, y: p.y - h / 2, width: w, height: h),
                            animated: true)
            }
        }

        /// Segnaposto e linea come layer sull'immagine: dimensione costante sullo schermo
        /// (raggio e spessore divisi per lo zoom).
        func redraw() {
            guard let iv = imageView, let scroll else { return }
            shapes.forEach { $0.removeFromSuperlayer() }
            shapes = []
            let z = max(scroll.zoomScale, 0.01)
            let w = iv.bounds.width, h = iv.bounds.height
            guard w > 0 else { return }
            let pts = points.map { CGPoint(x: $0.x * w, y: $0.y * h) }
            if pts.count == 2 {
                let line = CAShapeLayer()
                let path = UIBezierPath()
                path.move(to: pts[0]); path.addLine(to: pts[1])
                line.path = path.cgPath
                line.strokeColor = UIColor.systemYellow.cgColor
                line.lineWidth = 3 / z
                line.fillColor = nil
                iv.layer.addSublayer(line)
                shapes.append(line)
            }
            for p in pts {
                let r = 16 / z
                let dot = CAShapeLayer()
                dot.path = UIBezierPath(ovalIn: CGRect(x: p.x - r, y: p.y - r,
                                                       width: r * 2, height: r * 2)).cgPath
                dot.strokeColor = UIColor.systemYellow.cgColor
                dot.fillColor = UIColor.systemYellow.withAlphaComponent(0.3).cgColor
                dot.lineWidth = 4 / z
                iv.layer.addSublayer(dot)
                shapes.append(dot)
            }
        }
    }
}
