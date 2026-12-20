// Local eligibility only. No display capture and no automation or permission prompt.
import Foundation
import CoreGraphics

func relayDesktopActive() -> Bool {
    guard let user = CGSessionCopyCurrentDictionary() as? [String:Any],
          user["kCGSSessionOnConsoleKey"] as? Bool == true else { return false }
    return user["CGSSessionScreenIsLocked"] as? Bool != true
}
