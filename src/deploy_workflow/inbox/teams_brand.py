"""Images a Teams card carries inline, written by tools/teams_brand_images.mjs: do not edit.

A card carries its own images because the service has no public address for Teams to fetch
them from. Drawn at twice their shown size from docs/design/mockups/teams-cards.html: ``BAND``
is the navy field with the symbol's wave (shown behind the header), ``LOCKUP`` the symbol
tile and the app name (shown 28px high), ``PILLS`` and ``SHAPES`` each run state's
badge (22px high) and shape (10px), ``ICONS`` the meta icons (14px)."""

from collections.abc import Mapping
from types import MappingProxyType

LOCKUP = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAAOwAAAA4CAMAAADJouQfAAAApVBMVEUAAAAiRN0iVd0iVd0iVd0iVd0iVd0iRN0i"
    "Vd0iRN0iVd0iVd0iVd0iRN0iVd0RRMwRVd0iVd0zVd1miN2Zqu7MzO7d3f/d7v/u7v/u//8zZt1miO6qu+7/////"
    "//////////+7zO6Iqu7///////////9EZt2Ime53me5Vd93///////////////////////////////9Ed913iO7M"
    "3f/M3e4iRN0ECximAAAAN3RSTlMARIi73e7/iERmZlUzM8wREZn///////////////8RzJn//0R33f////8iiLvu"
    "ZqozVf////9VMY4peQAABRZJREFUeNrlm+t22ygQgGkSu7nvtrZTN7VAjiCxQQiRtPv+j7bHlkADQtc0OUfJ/FKI"
    "pJkPZoYBYYSMfDk5PZvNW2R2dvr1HH0EuTib95Kzy8mjXvVEPeJeTZx1Nh8gs0nTXs0HyoRpr2dDYWc3k4U9mw+W"
    "28nm4fkIuZgm6z+zMbCzfycJezkfJdOcbr+Ng/02SdjTcbCnHzYXf18sV3c/1j9hHTVJ2C7Q+1+bu6gUmKE+Huz9"
    "0oJ6sPOPBvtrFbnyzrCYRFEUvwfsYuNw3m03m4f3gU0opTRBCLGjZvrGsI9PW8C53uz29Xua38hFSiRL42ykRUdG"
    "hhAu1LPWmzNF2EFZ7rXrQztJRd4Me/+4XyxXa0D64+E5PPJN2jWrHo7xa2Dz4iWypVvTSpcUsAuqdqYbYCNftvvG"
    "gG7Qr9wX6FfAIjiyScxq4Zu5uiQ3/0iddtUHdrv73pK9WgyFkrwClhzfcIwG3+pAv1bKpNesumC3Lx3zb9DOtKY/"
    "ysfD4lRGsshPAdisris6ho2oNWfNsOvVctFdVQXjtXx5SvOclv1LxsMCqcNy47yx5pkZZFINrMyqDmEh2Ifdy2J/"
    "3684DpkpnY4ktrcPcwlFKFdMsiKPYHFIogpOK5imjKkMV7DcPEdpYTOl2neitPgrl5UfFVccDj/vWS4OgM3dpIQL"
    "A+KynSvby5jYpJL5XhFlFrbwRyc4pTvWhtXOU8pegf5nKgS775AOWOXZI0r9BSyxnpbDDELgvWDG6IDV7pAhFFvG"
    "4qKciTTlfaeeYeWidLMBwpIcVeXwHanpeidX8mggrHIHFnovM8Gct1ZQr4QFGTHk3mWhURojqUkrvIpAmZIALGWl"
    "/YxZOlIrJZmJIdA3TCVvC4uaYSlGCc+rPtFmeHgVgaWPQ9hQNma1WdziY2eelQq/BSxuqu7cui8FhpOyPQM36F6w"
    "suZFqnQcnxZUVn8zQXXAOvVNlhwkLU0WMKfI/rC8BitC6S5Bf3/qaXdj5tzl2pJCm0h/N9Y1N87sqocF0lpPtv3i"
    "ZffUKxvzBti0EVaXhmIwRF2wBPoC0A6jmMfSq1n7bLeZXagOWGajxpQ1LNbYwIpG2Kw0nYOg7oJV/lqXV3mPZ0q4"
    "BXTWC7YC7QErPD9Oy6ohdxQee1tiIMZ0PcCNc39RlZYOmzPHcd0BaCPdrQZNPdhdUSWmlHFhGXBZHBfWUvhgr2xs"
    "yn3sKouNEXlwPu5N2mPDjcCCtVQfIQ9WeFMPi23xB1ZonbBleShzJ/1irxc8BwiSPj85pOvtcrF/vO9c9dhlF4lj"
    "ZstDDxbb2hVXXNWMKKJGWIIDS6yIpYqYawG4FdVZGrlVXT1KH7Zrh3T53HvxXl9QS+zDmjGJYKoUbbUxzGoNRShc"
    "t9Z2SyqXgADL7e+1e9ufpv22hm0ZEWD1YREJWNIBy+qw1aLQPlMMIJfh9tZy8edmMXgPykZqBBzPh3V2b5S7+j6s"
    "VgKwOgDrUylnc70S0VkbrzeLEXtQx8xqTSA5DGUd2m9ltgTBzMS4MLAU4GkZqs90haVgMZNU7SzvWPX8Xu47P723"
    "fbZIqBAZb/+0oUVMvQVnIuJs6E4zTjIRU80D3xVELGjS/MlyfbfdPCweex39muSHrdvP9DF65DGDk0nCno+DvUaf"
    "x4+neurragzsZE8v3n6egUXoZvhBzevJwqL/PtER3MGHqyf+Q4HrIcfmb9DU5bLvDyIu0EeQ86/dP3U5mbYH/w8r"
    "W5lb4K0p4wAAAABJRU5ErkJggg=="
)

BAND = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAABQIAAABwCAMAAABy1f2eAAAAG1BMVEUAADMRIncRImYAEVUAEUT///8AImYAEWYA"
    "AEQsScBVAAAACXRSTlP///////////9+TZefAAACNUlEQVR42u3bQQ7CMAxFQeoEh/ufGAELBIIlUumfOUJdPTkN"
    "nE7AT2z/r8Y89ozOZ+8pSOCX/h1/RhIIEpjaPwkECfykR8qMJBAk8K1/M2hGEggSmNo/CQQJDO6fBIIE5n3/k0CQ"
    "wLf73xk6IwmE+ASumTsjCYToBB7+7x8SCBLo858EggS+CF//JBByE1jWPwmE0ARa/yQQQhNY+ieBEJrAlj8JhMwE"
    "Wv8kEEITKH8SCKkJXPIngZCZQD99lkAITeBy+pVAyEyg/EkghCZwOfxKIGQm0NWHBEJmAtvZVwIhMoHqJ4GQmUD1"
    "k0DITKBbXwmEyATWUD8JhMAEltVPAiEygVY/CYTABFaPMS+epQRCVgJr2fskEOISeE+f9kkgJCXwdt5VPgmEoARW"
    "ryF8EghH1VVV3d3rbjzMKXoSCCCBABIIIIEAEggggQASCCCBABIIIIEAEggggQASCCCBABIIIIEAEggggQASCCCB"
    "gAR6BoAEAkgggAQCSCCABAJIIIAEAkgggAQCSCCABAJPk92TQPiZjd2TQJBACQQkUAIBCZRAQAIlEJBACQQkUAIB"
    "CZRAQAIlEJBACQQkUAIBCZRAQAIlEJBACQQJRAJBApFAkEAkECQQCQQJRAJBApFAkEAkECQQCQQJRAJBApFAkEAk"
    "ECQQCQQJRAJBApFAkEAkECQQCQQJRAJBApFAkEAkECQQCQQJRAJBApFAkEAkECRQAiUQJFACAQmUQEACJRCQwJAE"
    "XgGWgGTYLPJSgAAAAABJRU5ErkJggg=="
)

_PILL_queued = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAAJwAAAAsCAMAAACnrCEKAAAAn1BMVEUAAADMzN3MzN3MzN3MzN3MzN3MzN3MzN3M"
    "zN3d3d3d7u7u7u7M3d3MzN3M3d3d3e7MzN3M3d3MzN3M3d3d3d3M3d3M3d3MzMyqqqqIiJl3d3e7u7uZmZl3d4iI"
    "iIhmZmZEVVVERFWImZlmZndmd3eqqrt3iIi7zMyqu7tVVVWZqqpVVWa7u8yZmapVZmbMzN3M3d3M3d3M3d3d3d3M"
    "zN13azUKAAAANXRSTlMAM3eZu93u/1X///8zzP//ZneIiCIiRP///////////////////////////////6pmVRER"
    "InP50acAAAN6SURBVHjazZnbeqIwEICjItMYldpuy1HGiK5ltXW7u+//bPslBE0CoTdtzVwocQR+5pCZBEIsGY0n"
    "wTSEb5ZwGkzGIzIo4+DbsQzEYOxEu5sCAJ2xG8mMAsD0rhdtvgBYRuymEi0BgnmX7R5gOWM3l9kS4L4TbQCUeSEU"
    "YGWyPQAwX2QG8Gj6dMk8kqXu2blHdpMCcJnzfoSesTEG4ZOCC3zJBT0rgobt2T82Qfcs4RY9To2TNMvSJO4/My/W"
    "WZp8Fkec5z3WgYUsWl3D0RKVlD2nJRveyPZz4CrOyz7T3cmIswtDXuFFqtw+q+QXqb4Qjsmo60wjOSLu9rHwraC0"
    "6BJB9TPZS8byK+GgJx1ohZi2hThFrAw9FUyHy5EISkqbf7TfjOb7Q3s4oGOMHV7ACSdS4gGsTqS8sjHGUsTSNlx6"
    "PSwZiznn4nY551xeFKXL1zLWB3TKCTx3wEXwSALLq4C408c7RP0fyPlGO+YdAFqrgMzYsE7+qKQ3PCDoTCQviMYk"
    "8cuMOs75hT2Vt7YAjiJRCuy1qqGTYZEVOzfcgkwtuALxoI9PiIUJl+ouji0A8Ske5rXHqqZOnJ2o7O+Hm3aSNUM0"
    "gpAiZmY+vF7Sugeu5Lxun2JY146oEy4kYRfO/MGAY/qVxLODBSB8VguRdhnSvbWJUbvhbLemiEbRio3kZRvOUZ+O"
    "7ZjjXA/zId3lMdHtVjshEsS9Pt6bCZI1t6sQqXjk4zWuktY6x1clp0EdqqR1W25BzhbcwXSjcLOeIMIGKO+GwnBF"
    "AxcrbMa2rWVjGg3rSjUpuWPu3J2E10Z6pohrQ31srtVU2OM1DCNuZGTRfA/oEtU6ZNxVIcZkPlS+WKd8SWPwza6S"
    "cFS5hddl3QDIqM8Koa6HdVQ0N1i+cSfciHTSVS/8u27hZ6drVDeTyr4ZoCpRR6Xc0A90sRo4Yg5CQsh5sGXa5d1H"
    "ujRNtVYjM9rWz6xJR/qhbi9sdzyVDrhzf5euNZuRu3ktrpUsNlvmOKb6wK2jcfRBn97tNkVnU2RZkQ8vLort9utW"
    "H2qFM/drRd2uq0ceLw3Pat36FELkF1t0XVSTkcfbEYT89ngjh5CVT7YDsLaG333aPHzvbAmHftBRCHu2/P9MPDAe"
    "BZj87d9PDwCWN+SjYi/9n/NNxHy1uOVLksV4PvwS59/qVq+XVk82y3/zeGHRRJ3PEwAAAABJRU5ErkJggg=="
)

_SHAPE_queued = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAABYAAAAUCAMAAAC+oj0CAAAADFBMVEUAAABVVVVVVVVVVVWH3s5DAAAABHRSTlMA"
    "Var/oA4xLwAAAGBJREFUeNp1UdEOACEIEvj/f765rJOavNSYgmJEAaREIgxUgY2EGmAsEAF0vvem2vnRXLglunvJ"
    "wO2zHP/Tx+Jq8h0WMdCDyEAPA4budXQiseVxR8U3wifY6QzZkALnZh+bvAHLJxmJIgAAAABJRU5ErkJggg=="
)

_PILL_running = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAAKIAAAAsCAMAAADRlpOBAAAAsVBMVEUAAAC77v+73f+73f+73f+73f+73f+73f+7"
    "3f+73f+73f+73f/M3f/d7v/u7v+73f/M7v+73f+73f+qu+6Ime5Vd90zVd1ViN27u+67zO7d3f/d3e6Imd1Ed90i"
    "Vd0iRKozVbtmiMzMzO6Zqu6Zu+7M3e6Iqu5EZrtEVbuZqt1Vd8yqu91md8y7zP9VZrt3me53mcyIqt13iMxmiN0i"
    "RLszZt2Imcy73f9Vd7tEZt273f8LzD72AAAAO3RSTlMAEVWZzN3u/7t3M2b///8i/4hE////////////////////"
    "////////////////////////////qv//EWnx8oAAAANkSURBVHja1ZnrVuIwEIBZLp0iTRAqrsWaoWDFAosKBd19"
    "/wfbk/SeTlE4x9M6P4QZafI1M5NkklZLl1/tTrdnQB1i9MxO/6r1ibRNqF3M/gnAQQ8ALMZ4bcKYBQC9dgXgsAsA"
    "NeKlmBaASfq7bzQCUEECwKBM2AGweGPkGqAUkaPGDGE6kCMtURpGqBgLvr5qHKFizOXM0GgeoWQ0himiCde8gXIN"
    "ZkI4blIu58WCcYzYJdxs30xub3/f2KV/3NlKnOnZHd67rsvOdHU3XpfLg2g9iFgmOgomMvPOjF8HEefnDmM7jkS9"
    "r4XIyWMFIuLM/25EFkcjAEX45LCYcaEjLj3Pe5aMy7P6mwZBcG54AJDJYkn/yoFNxnGqIQby018h4lTuTVi8R2Hp"
    "X8f2c7ZEI38iW7LvWNYOlTAj3c8PQkzUlzQeKUTuI+Ja6WvZMSI6nG8Q164c4JV8r6ImH/B1I2fyVXEzR0RGeXpE"
    "hKIjxC0rIIo/FOJ9BeI2CtQt17V5ipgz8lUc11WIpppyitYnIV54EXFBIbpRjyVExNe3GaVliDnjTg5nEEiNRpTT"
    "Tk9D3Atha4j7IuImCIKdbNTjFKId+fRN13KImTGMBpOFNCKHHpHQhzQ/UsQDPekEnESMrTtdyyGmRj9pxq1CNFqt"
    "llFGZF9D9HwKcSV/tU0Qc1qGmBnXkY1z+xSi7uiJEI6GOCkiro7HY7Wjd5wnn0UtQ8yM62jmOoHYI1boFyGeNMQb"
    "Kl28qNFY9y9DjB+rdHSULu8aoi3EQZt0bArRiVoPEV3OeXAZonz8Q648YRXiOzV1/01SmArFDHEaZeYyWgc/LkSU"
    "k8721KTTV0XBZwugRSLG32Qf4W6JFyKqd4uFUQugKg6Mc7cRGaIbLTKI+BxeiMg86ePVmkZUCV0ORs4fT2zGwhRx"
    "hvgqY1I6aekvL0Nk/vzeuWPKGVWhSNYF00nllpYQ37m8OJshzhjn85Dc2qWVgUkUBtZifzjsF99e1ARq3yl9raZX"
    "ekerquj6SqhjYTnVN7RXWZFaYwk4361my407pdz8/pNK/R9wYKKOnZpHOGj84V3pgHHQtCNQ4rx7bIDVlINkCwzy"
    "sHsoLzQYawIgdP5V3brIO4NabzWiSw1zeOLmZVz/1VD30wusui/YSgP4HzkQs+NtBH71AAAAAElFTkSuQmCC"
)

_SHAPE_running = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAABYAAAAUCAMAAAC+oj0CAAAADFBMVEUAAAAAVf8AVf8AVf9+IYDSAAAABHRSTlMA"
    "Var/oA4xLwAAAFxJREFUeNp9kUsOACEIQ/u5/52NRhgwYbp8gWIrcEXJlogm+UoF0kVslMTDYzfm01eoWGGBho8N"
    "83zDyiOuLunxYc94MBnw8MAMCbeYfMPzt6qh2Okb9gJ3kTG5AGV3Aq98vaSDAAAAAElFTkSuQmCC"
)

_PILL_finished = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAAKYAAAAsCAMAAADYfTP7AAAArlBMVEUAAAC73f+73f+73f+73f+73f+73f+73f+7"
    "3f/M3f/d7v/u7v+73f+73f/M7v+73f+73f+73f+qu+6Ime5Vd90zZt1ViN3M3e6qqt2Imd27zO4iVd2Zqt0iRKrM"
    "zO5Vd8xmd8wzVbuqu92Zu+6Zqu5miMwiRLvd3e7d3f+7u+53iMxEVbtEZru7zP9VZrt3mcxmiN0zVd2Imcx3me67"
    "3f9EZt2Iqt1Vd7tmiO673f8PG032AAAAOnRSTlMAM3eZu93u/1X////MZv+IIkT/////////////////////////"
    "////////////////////qv////8RRQPZgwAAA5pJREFUeNrVmWl7ojAQgKtFUjJua1NdFnRQsCJV6/bcbf//H9sn"
    "Bwg51LUfpPNByQTlZY5MjosLQzrdS6/nk7OI3/Muu52Lg9L1zgTYgPW6eyGveoSQgFI4o1AaEEJ6V07ITp8zQguE"
    "k3oO3/8ghLQCUoASQn5Yo5KQa2iRXBNiidCbFpmyMuiNxeMtoxScmt87LaQUnI08GvhtpOSc/qCG6bUre+p55O0o"
    "b0kALZWA3FaYfYvL2d1wNPp5x4yOkO0E4FcUmbdYlCFj8UEmxhg13N6vSqRpzGA4VjLU+ya4kwSmiDPjcRblBDE9"
    "iImImWnOqyoy9XeYj2syPysmraKTEK3rftyQewNzoSSEbDIxnW5RnowJhDgSKBhrEmgPzOvzGTGfEp9LFtO6EiCM"
    "M6WSmEmW1KI120Vr8cAKB2aZRDe6z4c65tCNOUNcAYSI6XKN5WOkEuKNiIxNqDAfeCuVbA/i7nwi/2XFG+vQiklV"
    "ydRD83FsyOMBzITTyHCNK2VcRnAeNyK6gFqf4IzkderA9NRwtDcy9eh0YeI24kbZVsotIkYZ100V5iLiJJG6fyVa"
    "DIDx1u9ogw5MOST1NMwnE/NJS6FcyrRhTcmHFSZK13NTUfGrCAByAb1SRp2J1kKMGfK9TEwgPWuij0zMkX1A2tYx"
    "I9VXlMoUcU0BKIuV0xMJtgbYIC5A+j4HWMv3EVa1YfoC09cwn03M5yMwExVyy1Ip8mK7ymg9VCKR8SIS0zTNETGk"
    "JV2xF1N3+tDEHB4Rmzyfkzqm5ETEl9q4Kb7DWoVAFsoIdY2bpdP1iv5qYr6ehAlhNM1F6miYnGc2URJCmfDF3hR6"
    "0zCZiclOwAyzjD882Yq0amJuZSgDDZdUxKaorZkD8806vNN3nfIdTsB8UEaaiL4m5gtiHsrij1RkegxANw7Mrlpg"
    "fKFYujF5ZuBswgfHXLdmyJUrMVKWdWCxStFRLNVCw//fqcdxscl2WaJjQpKXgwX35B95vbZPPXw1Q3ozJnL3+ydy"
    "ezGLXU3fypqeNTN9zb+Tv6KMRvJfRLWcFmvrRO7NvcaoTYuLryy5kjih7r5lrZEcXmV4lkVGMP8YjT7m514k0dqa"
    "rWNMjFsjjZW619alZVBF5jfaTvgmmzPfZatLbG+2b+PQssF51TLOa0Ks++8dvyU772r33Xdsvn9etumI4PLTfZbh"
    "teXAxRvsPRnqdPvnP77qH3PQNjj3YaDFkP8AjOF26Fciy04AAAAASUVORK5CYII="
)

_SHAPE_finished = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAABYAAAAUCAMAAAC+oj0CAAAADFBMVEUAAAAAVf8AVf8AVf9+IYDSAAAABHRSTlMA"
    "Var/oA4xLwAAAE1JREFUeNp9kdEOACAIAgX+/5/bqi3N6B5vDU0iJiAlElGgNkwSSuBpj9fFlVvyoQa8Ztd8DNxD"
    "jTYhRptNzHf6c3xPZQ7ralitSamzATrjA5FD7LWTAAAAAElFTkSuQmCC"
)

_PILL_failed = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAAIoAAAAsCAMAAACNHNClAAAAb1BMVEUAAAD/zMz/zMz/zMz/zMz/zMz/zMz/zMz/"
    "zMz/3d3/7u7/zMz/zMz/zMz/zMz/zMzuiIjdu7vu3d3MiIjuzMzuu7vdIiKZIiLMmZm7ZmaqMzO7VVXdqqqqRESZ"
    "MzPdmZnMd3eqVVX/zMy7d3f/zMxNAouPAAAAJXRSTlMAM3eZu93u/1X//8xmiCJE////////////////////////"
    "qv8Ru5ZlPwAAAstJREFUeNrNmGt3gjAMhgG5SNlUSrGARdHt///GnbRFoKR1m0cwn+yF08fkbQjxPMP8YBNGcfJC"
    "i6NwE/jeAwvCl0JMgMLAAbKNYE9KFrAUToq2FhA/W4pjoAnROH0sC9LDfCAqWRxEw8wU87kKiWT5nEWHrGRGjPz1"
    "SIBlpN1dvE50+hjFuztKuCYJsIQ9yX7N8KgQ7TVKhjvlcMD/Qz4YNdaKomCEsDxn1mNZnpdzt2Q63eNOORyPKAvj"
    "g1XGmpqqOa+tKBXnDeKWrUMph+MRZ3kFSq8W1CmSBGUBlFOtLDfPqSr2HxSSJFbRahKMBVAmUqCl6EVDKfwYoTAx"
    "kg0TpR1lL1N+aidBWAwUVstQtaUOkBihVHKpUb4rGxgUBYqSyvQfJi6SOcsUhZ173ZQzlKJfgu30vhFDIVIsWeIk"
    "mbFMUU6c8/oCnmlNFME5PxedZmk551c1QlHgOkeJm8RkGd8gQjnnnQ4FNVBahZeeOS/kUzCZ21Ai5ALNSAyWCQph"
    "rEy1B8opSqoGMk613CC13VpQYs/z4qdQCKGiu8pBPkXJZSyaBtR6Jne1dg6U/wRo0Art7lwGymWEzGmtokVI4QjQ"
    "c7IFNfK6yucoJVzdShsQnJ1eAdne5nnl95cZEAo9aaAQNUUIZVSJST7VWPLK7dkUd9GDWkHYblCrXhf6ARQlsBWT"
    "v0384JWTECeZcJlG+YKYCemIpugaNQlb2q625BVdVMZ/fx0OWmm0Lr/kS1mdKrgKm+hFC5mH6p34ZZYXCBXLoyJh"
    "lPilQ64lRKVHIeAlUJCQx7dC7QSFN5XAi4Sbq560lU6mUcYciyWjowF9VFGGfyooX1pn++uX2f7bfHzc3vGT7I0+"
    "VN/p832t9greYNmu1epB+nF+vHyQkiRGm3Hfm4UdkybJ5tvWowyhNbhMs1T2J3eOzq0fZEu1kLPHDe3dMo11xCE/"
    "21YDnATNoAwAAAAASUVORK5CYII="
)

_SHAPE_failed = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAABYAAAAUCAMAAAC+oj0CAAAACVBMVEUAAAD/AAD/AADZP3bhAAAAA3RSTlMAqv+D"
    "nH8wAAAARUlEQVR42nXRuQ0AMAgEQaD/oi3ZGPEt4QR8J/JLVZZSM1118avDXZuHFk+avGh4U/ehz4GhCY2kBekc"
    "Op5eRY+lGFpoB2rLAZHOIxe7AAAAAElFTkSuQmCC"
)

_PILL_capped = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAAJwAAAAsCAMAAACnrCEKAAAApVBMVEUAAAD/3ar/3ar/3ar/3ar/3ar/3ar/3ar/"
    "3ar/3bv/7sz/7t3/7u7//+7/3ar/3ar/3cz/3ar/3ar/3aru3czMmYjMiHe7d1XdqpnuzLvdu6q7ZlWZMxHu3d3M"
    "d0SZRCLuu6q7VRGqRCKqVTOqVUS7dzO7d2bdzLvuzMzdu5nMqoi7ZkS7ZiKqZkTdqojMmXe7iGbdqnfMmWb/3arM"
    "iFXMiGb/3aqHrbVmAAAAN3RSTlMAM3eZu93u/1X//////8xm/4giRP//////////////////////////////////"
    "//////+q//8RbeHjkAAABCxJREFUeNrNmf17mjAQx9GiV0zi+hJ5iUcZ4BS7Od3a7f//0/bkEphA6J712ZT7pQ1B"
    "8sl973IheF7HJtMbfzaHC9t85t9MJ96bNvUvjtVC9KeDaLczAAgWjHEuLmycM7YIAGB260SbLAFgcXGsFuICAHyH"
    "uh+ujtbgfehFG8Dd1dEILwDoRN49wEKMxBYA9x1NmRiNsZayk1GxEV2TFQ/z8WhaKzt/sHA+3ImR2R34hu0RgI8N"
    "jgM8Etzyr0WVqzAK4+RfRZhSiveFXVLRgsDpuGRocLlGY2v5T+ASREwdy90tRZzbcU9PA8/KsLZM/jc4saCoG4i4"
    "j3n+0SlCgYjlSq1KRNyw/wbHAXQ6BM6I/JTnn1zUISJuNRPX6iq6liYqkeZmxhgXbKeqpilEqlTjYi6VSpopSaXY"
    "AJwI4NG7d6u6z/M83zugM8SSNzOO9AgRaVxSjGrgrW5uNI9ERLnRzcgAqZLC4dnM6TP17NxwC7j3fGdxYF803Jd+"
    "l0LE2P6/LQ+RELKoQzAxcLZdMiEq/dc0t/V8yPQj+GcbuW44Br63dMJ9zcm+9jpi7YvWFa3uNtbeKg0cYrg6GBwN"
    "h8UxLAwPNU8UrcoESGn63HBLb+bKB+M4l+tWiNj6QaphbEdq4BIbkCnRFKkQaUHoobmHR4hrITLjXTnouZk7Wb/l"
    "1r458iFrB6GsdIBzZahsHJKAO4Jb1XNiYvNb3YzrWe3rFEtdRWLuzR1wLG+MOTzXvZaq8EByKoIjGo6IzwSX1KwJ"
    "I5GLotC+kqoOEDUMN3PE3PffcN/fiDm1ivdMsLBZlA2cyZdCq13Vd+u0VRLPTMX1NHfDsjoSQuZnJvsr5tFOrUAs"
    "ONcrRbaNVd9zcdtzUl+Lnq3J3R88pxPipQ/3eg732uksm0ftKRX0GEduMtHArRsd2zHHxcG2mEwZxRw5+ccQ3Itj"
    "EW45ruc6rUahr1UljV/rvG3g9B92INEqW4B1Rm5MNkmbykxnq35QhUOL8NSb9MrXaxuu4zp6MpZbSoHQiLJWiq4e"
    "ErPORWFpOmng7HTKDLJer7PwqAPhh/FmdqJy4i5fE6+Xrknesc7Wia2boI64EMxWADyRTHbF16RWa1sw9FooqnpH"
    "c2BmuUNbQlJnsnreS0fXpy5cd+vEY8NTmqpvSush4dvMwMWhRoj0eBquov7Q1mMqWdmK4pxF5Ds5sGV6oV168Le7"
    "dC53Z1sLweyWhDNulhIuba9ZSlhVnd9cb2DOful8t3703thtvsvO9gUN3Pvev/z6rZWPDY43b66+e7/5LjuG4VkC"
    "pWEYvmuzHFDEjf6letTHEeM+yKHjuTEdgXUO6G5hLAcmdwC9c+HJHIIRSMsCmDsOhX/ewNXxWABw89N9nu7XR/2X"
    "P1Wqj/r9h8EvEZPp8pofSZZ/+ojzcL3PSz2n/QKD+oAgx5bJMQAAAABJRU5ErkJggg=="
)

_SHAPE_capped = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAABYAAAAUCAMAAAC+oj0CAAAADFBMVEUAAACqVQCqVQCqVQAC8sHSAAAABHRSTlMA"
    "Var/oA4xLwAAAEZJREFUeNqVzkEKgEAMBMGk5/9/FoToujaIc2zqMFWf69YMihPjJCg2nnOK3zwxzmQUPzl3RvHK"
    "WTPbuVkbvviGh7Nn6t8OPCEBzfPsbVAAAAAASUVORK5CYII="
)

_PILL_rejected = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAAKwAAAAsCAMAAADPX6MyAAAAn1BMVEUAAADMzN3MzN3MzN3MzN3MzN3MzN3MzN3M"
    "zN3d3d3d7u7u7u7M3d3MzN3M3d3d3e7MzN3M3d3MzN3M3d3d3d3M3d3M3d27u7vMzMyImZmZmZlERFVVVWaqqqp3"
    "d3equ7u7u8xmZmaqqruIiIhVVVWZmap3iIhmZnd3d4i7zMyZqqpEVVWIiJlmd3dVZmbMzN3M3d3M3d3M3d3d3d3M"
    "zN191HHPAAAANXRSTlMAM3eZu93u/1X///8zzP//ZneIiCIiRP///////////////////////////////6pmVRER"
    "InP50acAAAPCSURBVHja1Zlrd5pAEIZRkcmKSkybgIzQ4GK0oqZp+/9/W89eXWTB46Unm/mgCIM8zL4zs7Ce17Be"
    "f+APA/hEC4b+oN/zzlrf/1TMGrLf70R9GAIAGYUO2IgAwPChFXU8AZhGoTMWTQH8sZ31EWA6Cp2y0RTg0apWABI6"
    "ZwRg1mR9AghdtBHAt6YGpqGjNj1VwtjRuHIDqNXc74HDrGEIwbMB67uYW2aW+UfWF7dZGe2Lhp1cIgISC0vsh+fz"
    "eXJb+sdx3BTCRDfZiwKborJFZjmMiNm52yVd10sQkTRD+6AVe9q4sly7k/xHGyzi/BrYV0S8FDbUqm2UrawoFC3J"
    "iyJrwOZ5XnDa5oClaXpmnOKrYKEtvfJC0RK+2YDlG0tEpPICRwmP9BgnNV0ny1gcIBmjUV41J2BqtcOqFHuC05kW"
    "UbTkiN2EDXPEkoeq5FFeKRnER7WUMvRv+lesJJSdOhE+WOvYChvJpus3a4GEtLEasBsB+1NdfmvAamUn8raEpTXY"
    "ulNxzAWLkKRobYVLYNpYj7CEiVcMG76lpaQUX2yoqzmVF94gYpFy4oRQ9k0pTU6c2He5o1UbrCheQ1uV5bQ2Vg67"
    "3W7TQoaEyj/fIxYadoG4YM4VC2Yk7ooHlRoJVnNiJ5aRCIEVdmgvBgZtk9UsXQd29CBIVEUSsKqApYj7UKtwvyhM"
    "2JoTUb9oC2zAYe2TGLJhsJtO2CoTl8SyLEsZEQ77auys2BmlpXTVnfQdxZ2wV8iAUkq5DEAMm7JYwmbmTpIjHiyw"
    "dadMxTvulMEtCbbjdPlKmoosS7q52snOqGSfNWHrTppx2Zlg79eWrgJxzT9F1xW9Rcf3VU8DNEfJc9DU7NHprGbf"
    "b2sKbzyb1Z+vDc2yRGelIaq4ApBlkIhZKiIay2pQd6qIrIS2DtaXjzTXtdtwx4eXsMpIdwfZfAVJLIomy52luJ+F"
    "ELmMIe7z+MSJJ+5mg22w8tEmuHgiI7ZWYitRSVIYHUxnDz12WxXRQvW7utNaTjztE5lAzrreL5oirjSsSuCkkK3U"
    "nBtkpTnlFfWuEHOWaLWQAq05jXiL2xA77PvdnmpIkoi/iFLV6Y2d6lfnmR0+9eea5uz7Stu3TUNufr71jbcG0zvC"
    "7v7He47e/R/FM0rT5P6sRCuW2XMADr3qbE68ay85vN4Xen3keb++0Is5z5u5GlsAy9LCh6svkz+sSwqBe7QEgpYl"
    "pt8Dx4JLAAZ/2tdrfICpI7yErdX87VwJG88mrizaTfrj84uMf2cuLIfOnptk/wA2hHOb5SVSgAAAAABJRU5ErkJg"
    "gg=="
)

_SHAPE_rejected = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAABQAAAAUCAMAAAC6V+0/AAAADFBMVEUAAABVVVVVVVVVVVWH3s5DAAAABHRSTlMA"
    "Vf+qfMM9RQAAAElJREFUeNqVkFsKACAIBGu8/52DMnstVP7oDqKrKf1EZtTklg2CglMIqsqJhViYy40NutpSrPrC"
    "VKMeeSzXNq+37Q+xbud83WMU2ZMBC+PZ23gAAAAASUVORK5CYII="
)

_PILL_interrupted = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAAMYAAAAsCAMAAAAJmjeLAAAAjVBMVEUAAAD/3ar/3ar/3ar/3ar/3ar/3ar/3ar/"
    "3ar/3bv/7sz/7t3/7u7//+7/3ar/3ar/3cz/3ar/3ar/3ardu6ru3czuzLuZMxHMmYiqVTO7VRGqVUTMmXfuzMzd"
    "u5nu3d3MiHfdqpm7iGaZRCKqRCK7d2a7ZkS7d1XMqoiqZkS7ZlXMiGb/3ardzLv/3arxFbBFAAAAL3RSTlMAM3eZ"
    "u93u/1X//////8xm/4giRP///////////////////////////////6r/EZ6GV4kAAAP9SURBVHja3ZrtWuowDIAB"
    "x+Joi6jdsh1ACtsQOer9X9550g+2sYKAPB5mfmg3Stq3TZq0pdfbk/7gLhiGcKMSDoO7Qb/3hQyCmwVowASDIxD3"
    "QwCIRoxxLm5UOGdsFAHA8P4ARH8MAKObBWjAjAAg8NrWQ2cgdiAPHq8AmHQGQoNEAC0PeQQYiY7JCOCxZVFMdE7Y"
    "nl31O0mhOWp+/hR2z6KcXYVPO4wAJqKjMoHAUTwD8K5icIBnizE+x6SYlPJ/QcdSJm2zGtsUBKIz+pUgYtweFMbY"
    "FeBIzZGPU8TMEz7urWfsT8YfkkbhKwx6e4W1LkWcnokhRtY72p5xPoa8DsbsAgwOYBw8Eudj6Onncznn2hZe6K21"
    "CJZIaUG1qXHGqoIzG2b+678LW58xhTh15llTIwRPZML9GCLSTv7YdvATMJaIK5kjYpGYudCyFIKVurTWPUDERBWY"
    "VoUlYkGfKMS1EDEpm1L9V6bfGYn31Igko4eZH2OkU5KgHcBPwNggTnPdUs7qGPzVFjNmMOg5rQqbBsacKpr6ZQOj"
    "qWZRmIfci8G0c4wvxUAs0zUNkogVtaqUSgQN4jSlxzeuMagry6rQxsBipgo9BIl6QyyUUoumGv5G85JqSi8GLbnD"
    "duw7EUMJwQvEbc3FmXmtayUG48VOiym0MYqFGe6s5uJNNWR6JTeNeDGG3oXqVAwKRa9Gs8OQbh1bI25075WwTmIK"
    "bYzUrkH0fYfRVLN7mnoxOIS9Xi+8FCPnpv2ihkHdKUiMtRuvF7VCGyMR1ew5jKaamf0OfekgxvBS3yhq3XIYJVaS"
    "nYahx5nsRlYYTTWliybpEaMaXxODhnFjZXkMo2zPRtycjUpN6mbj7xEXf78mxoeL5nHMuA9jiYhcCJ63fYNXGE01"
    "zjd4dgDj/eLwt4eRGKMwSww3z8qHIU1F6qfFyGMh4tz0P60veDs1ZHFbZobAG/4GegMbfR+DWspfyw8dwtZpSZFx"
    "4cOgirhdYYWB+WqV21GgnKYoy0VTDafolOnY5E9G9EY2vCQ13MMQWxfFV841pfBhkH2TvFVxw7zQ6zHLXRRvqGG2"
    "TuZPDUOd4b5fkqjXMLRmtslMV/lMd2WrPTd3vd8VBKV/WKRyhzHXo6zMUMazwqaedTViTnlXsZH+RP3d7mGjq27n"
    "eJzMjyXtLIlde2bBZXNf/aaaOIkPnro99w7sm35K5t7Ny5lnI0F1SsW7isFrJ1VBe7H6GVkopb63aYysZ/yi47Zf"
    "cvj5W46i9fVGFy8GWhcc99C1g9wJgOf+rx9C1CHDYhGE3su/zzvoDAiLAO4+D93FBu5C+XZP0N2FcvB05Ga8Pxh3"
    "4Xp//PUPFZ5u/8cWnon4Bxpb1PT2V5mxAAAAAElFTkSuQmCC"
)

_SHAPE_interrupted = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAABYAAAAUCAMAAAC+oj0CAAAABlBMVEUAAACqVQC2RMhoAAAAAnRSTlMA/1uRIrUA"
    "AAAWSURBVHjaY2AgFTCCAApjVJiWwsQDAJIsAKGhZtIuAAAAAElFTkSuQmCC"
)

_ICON_person = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAAB4AAAAcCAMAAABBJv+bAAAAS1BMVEUAAACIiIh3iIh3iIiIiIh3iIh3iIh3iIiI"
    "iIh3iIh3iIiIiJl3iIh3iIiIiIh3iJl3iIh3iIiIiIiIiIh3iIh3iIiIiIh3iIh3iIjw4oEAAAAAGXRSTlMAM3eq"
    "d4j/zGbuZhHdmRERIlVVREQRIrsziBVyPgAAAL5JREFUeNqtktsOhCAMRBGWwWrFFbzs/3/pJiorSn0xO09NTlKY"
    "mSr1L1XamFd1Ry1WaZkaAM4BMBKtQY1SqrVALWBOWztwST3Qb9P7N2UaQGkEQoEjcOAoLd8dj8Ak+XLb4ERnnsB6"
    "GDSDesl4pC01GuXYJkMAmf6+lHl+1KXvHKe32XX+TPWOktZ28sjYNiGuCo3lU3AtYzlvW8BHcgG4/HgGhuPlsmHK"
    "bkLAnJ2cTm0cchn23ae46av1R/oCCc4HG/2JA2UAAAAASUVORK5CYII="
)

_ICON_clock = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAAB4AAAAcCAMAAABBJv+bAAAAS1BMVEUAAAB3iIiIiIh3iIh3iIh3iIh3iIh3iIh3"
    "iIiIiIh3iIh3iIh3iIh3iIh3iIiIiIiIiIh3iIh3iIh3iIiIiJl3d4iIiIiIiIiIiIjVur1rAAAAGXRSTlMAM3eZ"
    "u3cR3f9m7sxmiCIiM0RVqhEiRBFVACksjQAAAPFJREFUeNqNk8sWgyAMRINBMoVirbS1//+lPbwU1EWzYeAGiWEg"
    "+jfUwFrzqK6YGQQlZDRHeovr1jE7G8W9px6An7J+xMnY0hGQOaGU8pSOL0DIBQCvJAKwbFVZSKkdeGQlsK/9YHXE"
    "CvAF203tmDxsFk/AnPEb+CTBNa/DZMFpdNBXuC67kkZEE+DXohnuiE3suzcdDmWMscaG4p53hZKGpr8TIx+K8tFb"
    "U0/q+zjlKpfaaD7fP2/d4NqBJj77HgPIwR9GYOsf0rde6BYB+HZmkcaBSoDhZKbLSWNF0Z61XFiRaG2MPJgrq8/p"
    "GQwz/R8/XFcJ/aHDlnkAAAAASUVORK5CYII="
)

_ICON_document = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAAB4AAAAcCAMAAABBJv+bAAAAQlBMVEUAAAB3iIh3iIh3iIh3iIh3iIh3iIh3iIiI"
    "iIh3iIh3iIh3iIiIiIh3iIh3iIh3iIiIiIiIiIiIiIh3iIiIiIh3iIjiQAsIAAAAFnRSTlMAEVV3maq7iCLd/+4z"
    "zCIzVWZ3RERmFLebigAAAL5JREFUeNqV08sOhCAMBVCUgcqtio/h/391gogWZOHchTE5sRSoSr1I1+uPsUdoeOjg"
    "cIfHmifAGjrCAM+lemDJ77EO+4JXsLrZcOUbnGAaGbwL1phEG6Sii/5JsIWz1kHUK3jJ+/s2WY3n/nSbc4ebYPdk"
    "es9TfFyhBtubbYPn75Xh/7W7PX3q23ytHWrWsXjuPF2WE6cWWmsHwagZWOUw9aX2gC9G8ZzEFIPikmY5yEdcMa1d"
    "OH+CFBPUu/wAqpQMuYZMRmQAAAAASUVORK5CYII="
)

_ICON_layers = "data:image/png;base64," + (
    "iVBORw0KGgoAAAANSUhEUgAAAB4AAAAcCAMAAABBJv+bAAAATlBMVEUAAACIiIh3iIh3iIh3iIh3iIiIiIh3iIh3"
    "iIh3iIiIiIiIiIh3iIh3iIiIiIh3iIh3iIh3d4h3iIh3iIh3iJmIiIh3iIiIiIh3iIiIiJl+ZyupAAAAGnRSTlMA"
    "M6pEu/9EzN1VVWaZZiIiESKI7hERM3d3EQEGRRgAAADpSURBVHjanVNbEoMgDFQk4ItKxaq9/0U7SWAIPjqd8gXu"
    "JtlkY1X9fmql6luw0QAA2lyDFgDaFgCsuQZtV1WdPRN6iuz40bWRWYB9Zg+SMCLoyloOCSNdMVY9SnhS2ANdPYbD"
    "+BQgf/Hx6eeAz0mAYfYi2cKEV8wV5iVjj0yYBTgl5WqlEhsSIGyUdlVROYpkJ/weYE8ggIpjwSa1sKrWYohpTMkq"
    "Mu4wJ5esMjThQQyBiQMKszZHDixdJ/LOyl2qpw+WvLcQWLmwhA2WWggUDn9dh2KZiGmb07ZRR6T8ZlcNL3L9329w"
    "dT7nKAs5xA7TegAAAABJRU5ErkJggg=="
)

PILLS: Mapping[str, str] = MappingProxyType(
    {
        "queued": _PILL_queued,
        "running": _PILL_running,
        "finished": _PILL_finished,
        "failed": _PILL_failed,
        "capped": _PILL_capped,
        "rejected": _PILL_rejected,
        "interrupted": _PILL_interrupted,
    }
)

SHAPES: Mapping[str, str] = MappingProxyType(
    {
        "queued": _SHAPE_queued,
        "running": _SHAPE_running,
        "finished": _SHAPE_finished,
        "failed": _SHAPE_failed,
        "capped": _SHAPE_capped,
        "rejected": _SHAPE_rejected,
        "interrupted": _SHAPE_interrupted,
    }
)

ICONS: Mapping[str, str] = MappingProxyType(
    {
        "person": _ICON_person,
        "clock": _ICON_clock,
        "document": _ICON_document,
        "layers": _ICON_layers,
    }
)
