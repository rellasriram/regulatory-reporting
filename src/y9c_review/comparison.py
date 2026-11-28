"""Readable word-level comparisons and source-page highlighting."""
from difflib import SequenceMatcher
from functools import lru_cache
import re
import unicodedata
import hashlib
from collections import Counter
import pymupdf
from y9c_review.documents import STORE, get_document


def words(text):
    text = unicodedata.normalize('NFKC', text or '')
    text = re.sub(r'-\s*\n(?=[a-z])', '', text)
    return re.findall(r'\S+', text)



def comparable_sections(sections):
    """General guidance is one identity per schedule/part, independent of pagination."""
    grouped={}; result=[]
    for original in sections:
        section=dict(original)
        if section['item']:
            result.append(section); continue
        key=f"{section['schedule']}:{section['part']}:general"
        if key not in grouped:
            section['key']=key; section['source_pages']=list(range(section['page'],section['end_page']+1)); grouped[key]=section;result.append(section)
        else:
            target=grouped[key]
            target['source_pages'].extend(range(section['page'],section['end_page']+1))
            target['text']+='\n'+section['text'];target['end_page']=max(target['end_page'],section['end_page'])
            for field in ('explicit_codes','catalog_codes'):target[field]=sorted(set(target[field]+section[field]))
    for section in result:
        section['fingerprint']=hashlib.sha256(' '.join(words(section['text'])).encode()).hexdigest()
    return result


def review_sections(document):
    """Keep published validation tables separate from instruction wording."""
    metadata = document['document']
    sections = document['sections']
    if metadata['kind'] == 'instructions':
        from y9c_review.regulatory_edits import checks
        first_appendix_page = min((edit['page'] for edit in checks(metadata['id'])), default=None)
        if first_appendix_page:
            sections = [section for section in sections if section['end_page'] < first_appendix_page]
    return comparable_sections(sections)


def alignment(previous, latest, delta):
    if not previous or not latest:
        return 'unpaired', 'No matching item identity in one version. Check for renumbering or extraction gaps before treating this as an addition/removal.'
    if delta.get('possible_reorder'):
        return 'check_alignment','Same words in a different order. This may be extraction order or a real clause change; verify the PDF rather than assuming no change.'
    if not previous.get('item'):
        return 'guidance', 'General guidance is grouped across pages; confirm section boundaries in the original PDFs.'
    a,b=words(previous['text']),words(latest['text'])
    overlap=sum((Counter(a)&Counter(b)).values())/max(1,min(len(a),len(b)))
    if overlap<.45 or len(a)>3*max(1,len(b)) or len(b)>3*max(1,len(a)):
        return 'check_alignment', 'Large text or boundary difference. Verify both item headings and page ranges before interpreting the highlights.'
    return 'matched_item','Matched by schedule, part and line-item identity. Text differences still require analyst source verification.'

def word_operations(before, after):
    """Trim identical boundaries before aligning long instruction sections."""
    if min(len(before), len(after)) <= 4096:
        yield from SequenceMatcher(None, before, after, autojunk=False).get_opcodes()
        return
    common = min(len(before), len(after))
    prefix = 0
    while prefix < common and before[prefix] == after[prefix]:
        prefix += 1
    suffix = 0
    while suffix < common - prefix and before[-suffix - 1] == after[-suffix - 1]:
        suffix += 1
    left_end, right_end = len(before) - suffix, len(after) - suffix
    if prefix:
        yield 'equal', 0, prefix, 0, prefix
    left, right = before[prefix:left_end], after[prefix:right_end]
    junk = None
    if min(len(left), len(right)) > 30000:
        # Generic words in long grouped appendices make poor alignment anchors.
        # They can still be included when extending matches around distinctive words.
        limit = max(40, len(right) // 750)
        common_words = {word for word, count in Counter(right).items() if count > limit}
        junk = common_words.__contains__
    matcher = SequenceMatcher(junk, left, right, autojunk=min(len(left), len(right)) > 4096)
    for tag, i, j, k, l in matcher.get_opcodes():
        yield tag, i + prefix, j + prefix, k + prefix, l + prefix
    if suffix:
        yield 'equal', left_end, len(before), right_end, len(after)


@lru_cache(maxsize=256)
def word_diff(before, after):
    a, b = words(before), words(after)
    possible_reorder=a!=b and Counter(a)==Counter(b)
    left, right, changed_a, changed_b = [], [], set(), set()
    for operation, i, j, k, l in word_operations(a, b):
        if i != j:
            left.append({'changed': operation != 'equal', 'text': ' '.join(a[i:j])})
        if k != l:
            right.append({'changed': operation != 'equal', 'text': ' '.join(b[k:l])})
        if operation != 'equal':
            changed_a.update(range(i,j)); changed_b.update(range(k,l))
    return {'before':left, 'after':right, 'removed_words':len(changed_a), 'added_words':len(changed_b),
            'changed_a':sorted(changed_a), 'changed_b':sorted(changed_b),
            'possible_reorder':possible_reorder, 'wording_changed':bool(changed_a or changed_b)}


def section_pair(before, after, key):
    old, new = get_document(before), get_document(after)
    if old['document']['kind'] != new['document']['kind']:
        raise ValueError('Choose two versions of the same document type.')
    a = next((s for s in review_sections(old) if s['key']==key), None)
    b = next((s for s in review_sections(new) if s['key']==key), None)
    if a is None and b is None: raise ValueError('Section not found in either version.')
    diff = word_diff((a or {}).get('text',''),(b or {}).get('text',''))
    return old['document'],new['document'],a,b,diff


def normalized(token):
    return re.sub(r'[^\w]', '', unicodedata.normalize('NFKC', token).lower())


def mark_rects(page, tokens, phrases):
    """Highlight an exact code token or an exact heading phrase on a PDF page."""
    words_on_page = page.get_text('words')
    norms = [normalized(word[4]) for word in words_on_page]
    rectangles = []
    wanted = {normalized(token) for token in tokens if token and len(normalized(token)) >= 4}
    for index, word in enumerate(words_on_page):
        if norms[index] in wanted:
            rectangles.append(pymupdf.Rect(word[:4]))
    for phrase in phrases:
        parts = [normalized(part) for part in str(phrase).split() if normalized(part)]
        if len(parts) < 2:
            continue
        for index in range(0, len(norms) - len(parts) + 1):
            if norms[index:index + len(parts)] == parts:
                rectangles.extend(pymupdf.Rect(words_on_page[index + offset][:4]) for offset in range(len(parts)))
                break
    return rectangles


def validation_edit_rects(page, edit_number, target):
    """Locate the edit's row using its printed number and target code."""
    if not re.fullmatch(r'[0-9]{1,10}', edit_number) or not re.fullmatch(r'BH[A-Z0-9]{6}', target):
        return []
    page_words = page.get_text('words')
    for word in page_words:
        if word[4] != edit_number:
            continue
        box = pymupdf.Rect(word[:4])
        vertical = box.height > box.width
        lower, upper = (box.x0, box.x1) if vertical else (box.y0, box.y1)
        axis = 0 if vertical else 1
        row = [other for other in page_words if lower <= (other[axis] + other[axis + 2]) / 2 <= upper]
        if not any(normalized(other[4]) == target.lower() for other in row):
            continue
        for other in row:
            box |= pymupdf.Rect(other[:4])
        return [box]
    return []


def highlight_rects(page, section, changed_indices):
    """Align extracted passage tokens with actual page words; retain exact PDF boxes."""
    if not section or not changed_indices: return []
    source = words(section['text'])
    source_norm = [normalized(w) for w in source]
    page_words = page.get_text('words')
    page_norm = [normalized(w[4]) for w in page_words]
    changed = set(changed_indices)
    rectangles = []
    for match in SequenceMatcher(None,source_norm,page_norm,autojunk=False).get_matching_blocks():
        if match.size < 3: continue  # Single common words elsewhere on a page are not evidence.
        for index in range(match.a, match.a+match.size):
            if index in changed and source_norm[index]:
                rectangles.append(pymupdf.Rect(page_words[match.b+index-match.a][:4]))
    return rectangles


def section_comparison(before, after, key):
    old,new,a,b,diff = section_pair(before,after,key)
    pages = {}
    for side,document,section,indices in [('before',old,a,diff['changed_a']),('after',new,b,diff['changed_b'])]:
        matches = []
        if section:
            with pymupdf.open(STORE / (document['id']+'.pdf')) as pdf:
                for number in section.get('source_pages',list(range(section['page'],section['end_page']+1)))[:100]:
                    count = len(highlight_rects(pdf[number-1],section,indices))
                    if count: matches.append({'page':number,'words':count})
        pages[side]=matches
    return {'before_document':old,'after_document':new,'before':a,'after':b,
            'diff':{k:v for k,v in diff.items() if k not in ('changed_a','changed_b')},'highlight_pages':pages,
            'note':'Blue marks additions; red marks removals. Highlights show text differences, not a determination of regulatory impact.'}
