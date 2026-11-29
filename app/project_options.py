"""Fixed recommendations for project dropdowns; user may customize the visual style."""
VISUAL_STYLES = [
    'Hoạt hình 3D điện ảnh', 'Hoạt hình 2D', 'Anime Nhật Bản',
    'Người thật — điện ảnh', 'Người thật — cổ trang', '3D siêu thực',
    'Fantasy / huyền ảo', 'CGI / VFX điện ảnh',
    'Stop Motion / Clay', 'Tranh màu nước', 'Truyện tranh / Comic',
]
DIALOGUE_LANGUAGES = [
    ('Tiếng Việt', 'vi-VN'), ('Tiếng Anh Mỹ', 'en-US'),
    ('Tiếng Trung (Phổ thông)', 'zh-CN'), ('Tiếng Nhật', 'ja-JP'),
    ('Tiếng Hàn', 'ko-KR'), ('Tiếng Pháp', 'fr-FR'),
    ('Tiếng Tây Ban Nha', 'es-ES'), ('Tiếng Đức', 'de-DE'),
    ('Tiếng Thái', 'th-TH'), ('Đa ngôn ngữ — theo từng nhân vật', 'multi'),
    ('Không lời thoại', 'none'),
]
SUBTITLE_OPTIONS = [
    ('Tiếng Việt + Tiếng Anh (2 track)', 'VI+EN'),
    ('Chỉ tiếng Việt', 'VI'), ('Chỉ tiếng Anh', 'EN'),
    ('Không phụ đề', 'NONE'),
]

def suggest_visual_style(idea):
    """Local keyword heuristic. It is NOT AI inference; user chooses the final style."""
    idea = (idea or '').lower()
    if any(term in idea for term in ('xuyên không', 'cổ trang', 'triều đại', 'lịch sử')):
        return 'Người thật — cổ trang'
    if any(term in idea for term in ('anime', 'nhật bản', 'manga')):
        return 'Anime Nhật Bản'
    if any(term in idea for term in ('chú cún', 'chó con', 'hoạt hình', 'trẻ em')):
        return 'Hoạt hình 3D điện ảnh'
    if any(term in idea for term in ('kỳ ảo', 'phép thuật', 'thần thoại', 'fantasy')):
        return 'Fantasy / huyền ảo'
    return 'Hoạt hình 3D điện ảnh'
