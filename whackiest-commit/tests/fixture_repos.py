"""File sets for the throwaway fixture repositories (a few files each)."""

WEB_APP = {
    "README.md": "# Shop\n\nA small web shop.\n\n## Project structure\n\n```\nfrontend/\nbackend/\ntests/\n```\n",
    "package.json": '{"name": "shop", "version": "1.0.0"}\n',
    "frontend/src/App.tsx": "export function App() {\n  return <main>Shop</main>;\n}\n",
    "frontend/src/styles.css": "main { margin: 0; }\n",
    "backend/app/main.py": "from fastapi import FastAPI\n\napp = FastAPI()\n",
    "backend/app/auth.py": "def login(user, password):\n    return user is not None\n",
    "tests/test_auth.py": "from backend.app.auth import login\n\n\ndef test_login():\n    assert login('a', 'b')\n",
}

ML_PROJECT = {
    "README.md": "# Classifier\n\nTrains an image classifier.\n\n## Folder structure\n\n```\ndata_science/\nnotebooks/\n```\n",
    "requirements.txt": "torch\nnumpy\n",
    "data_science/train.py": "import torch\n\n\ndef train(model, loader):\n    for batch in loader:\n        pass\n",
    "data_science/model.pt": b"\x80\x02PK\x00\x01\x02binary-weights\x00\xff",
    "notebooks/explore.py": "print('explore')\n",
}

DOCS_ONLY = {
    "README.md": "# Handbook\n\nTeam handbook.\n",
    "CONTRIBUTING.md": "# Contributing\n\nBe kind.\n",
    "LICENSE": "MIT License\n",
    "docs/index.md": "# Index\n",
    "docs/guide.rst": "Guide\n=====\n",
}
