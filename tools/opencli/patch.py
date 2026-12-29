"""Apply only to the verified npm release. Run after npm ci."""
import hashlib
from pathlib import Path

FILE = Path(__file__).resolve().parent / 'node_modules/@jackwener/opencli/clis/xiaohongshu/search.js'
EXPECTED = 'c4778c5b190da0544becd5c0937e3dee02fe139daaa09f13416a8952cad14505'
OLD = 'targets[0].click();'
NEW = """if (typeof targets[0].click === 'function') targets[0].click();
              else if (targets[0] instanceof SVGElement) {
                targets[0].dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true, view: window }));
              } else return { status: 'layout', detail: 'unsupported_trigger' };"""


def patch(source):
    original = source.replace(NEW, OLD)
    if hashlib.sha256(original.encode()).hexdigest() != EXPECTED or original.count(OLD) != 1:
        raise ValueError('OpenCLI source changed. Review before patching.')
    return original.replace(OLD, NEW)


if __name__ == '__main__':
    src = FILE.read_text()
    fixed = patch(src)
    if src != fixed:
        FILE.write_text(fixed)
    print('OpenCLI SVG patch verified')
