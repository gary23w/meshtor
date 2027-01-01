-- Coordinates start at 1. Return a local ink index for each pixel.
return function (x, y)
    if x == y or x + y == width + 1 then return 1 end
    if x == 1 or y == 1 or x == width or y == height then return 3 end
    return 0
end
