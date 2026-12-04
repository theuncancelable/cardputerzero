-- Print playback stats to stderr when the file ends (used by bench_mpv.py).
local fps_samples, t0 = {}, nil
mp.add_periodic_timer(1, function()
    local f = mp.get_property_number("estimated-vf-fps")
    if f then fps_samples[#fps_samples + 1] = f end
end)
mp.register_event("end-file", function() end)
mp.add_hook("on_unload", 50, function()
    local s = 0
    for _, v in ipairs(fps_samples) do s = s + v end
    io.stderr:write(string.format("STAT hw=%s %sx%s@%s fps=%.1f vo-drop=%s dec-drop=%s mistimed=%s delayed=%s pos=%.1f\n",
        mp.get_property("hwdec-current"), mp.get_property("video-params/w"), mp.get_property("video-params/h"),
        mp.get_property("container-fps"), #fps_samples > 0 and s / #fps_samples or 0,
        mp.get_property("frame-drop-count"), mp.get_property("decoder-frame-drop-count"),
        mp.get_property("mistimed-frame-count"), mp.get_property("vo-delayed-frame-count"),
        mp.get_property_number("time-pos") or 0))
end)
