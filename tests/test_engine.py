from src.render_engine import split_pause
from src.google_doc_worker import parse_blocks


def test_pause_tag():
    assert split_pause("Xin chào [nghỉ 0.3s] bạn") == [("text", "Xin chào"), ("pause", 0.3), ("text", "bạn")]


def test_doc_block_parser():
    text = """Question_ID: Q1\nTrạng thái: [4_ULTRA_APPROVED]\nMã BM: BM_X\nVisual 1: Mở đầu\nVisual 2: Công thức\nVisual 3: Kết luận\nTTS 1: Xin chào\nTTS 2: Áp dụng\nTTS 3: Đáp án\n"""
    blocks = parse_blocks(text)
    assert len(blocks) == 1
    assert blocks[0]["question_id"] == "Q1"
    assert len(blocks[0]["beats"]) == 3
